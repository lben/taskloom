"""A real SSH + SFTP server on localhost for tests.

Commands run in /bin/sh with HOME set to a temporary "server home", so `~` on the
"server" is that folder; relative SFTP paths resolve against it too. Or, given `answer`, a
stand-in answers every command instead (where there is no POSIX shell: Windows).
"""

import asyncio
import os
import socket
import threading

import asyncssh

USER, PASSWORD = "tester", "s3cret"
INPUT_SECONDS = 30  # how long a stand-in waits for the client to end a command's input


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Auth(asyncssh.SSHServer):
    def begin_auth(self, username):
        return True

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        return username == USER and password == PASSWORD


class SSHTestServer:
    def __init__(self, home, port=None, host_key=None, answer=None):
        """`answer(command, environment, given) -> (exit code, stdout, stderr)`, if given, answers every command in
        place of /bin/sh, in a thread of its own: `environment` is what the client set for it, and `given()` returns
        the bytes the client sent on its standard input, as they came, once the client ends it (None if it does not
        within INPUT_SECONDS), as a program reading its standard input gets them."""
        self.home = str(home)
        self.port = port or free_port()
        self.host_key = host_key or asyncssh.generate_private_key("ssh-ed25519")
        self.answer = answer
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)

    async def _answered(self, process):
        loop = asyncio.get_running_loop()

        def given():
            try:
                return asyncio.run_coroutine_threadsafe(
                    asyncio.wait_for(process.stdin.read(), INPUT_SECONDS), loop).result()
            except asyncio.TimeoutError:
                return None

        try:
            code, out, err = await loop.run_in_executor(None, self.answer, process.command, dict(process.env), given)
        except Exception as e:  # (a stand-in that fails says so, rather than leaving the client waiting)
            code, out, err = 255, "", f"the stand-in failed: {e!r}\n"
        try:
            process.stdout.write(out.encode())
            process.stderr.write(err.encode())
            process.exit(code)
        except Exception:  # the client went away before the answer
            pass

    async def _process(self, process):
        if self.answer is not None:
            return await self._answered(process)
        # The command acts as a Taskloom on a server with no credential store (tests/credential_store/sitecustomize.py
        # reads TEST_ON_A_PC), and reads what the client sends on the channel, ending where the client ends its input.
        proc = await asyncio.create_subprocess_shell(
            process.command, cwd=self.home,
            env={**os.environ, "HOME": self.home, "TEST_ON_A_PC": "0",
                 "PYTHON_KEYRING_BACKEND": "keyring.backends.fail.Keyring"},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )

        async def feed():
            try:
                while data := await process.stdin.read(65536):
                    proc.stdin.write(data.encode())
                    await proc.stdin.drain()
            except Exception:  # the client went away, or the command stopped reading
                pass
            finally:
                proc.stdin.close()

        feeding = asyncio.ensure_future(feed())
        out, err = await asyncio.gather(proc.stdout.read(), proc.stderr.read())
        await proc.wait()
        feeding.cancel()
        try:
            process.stdout.write(out.decode(errors="replace"))
            process.stderr.write(err.decode(errors="replace"))
            process.exit(proc.returncode)
        except Exception:  # the client went away before the command's answer
            pass

    def _sftp(self, chan):
        home = self.home.encode()

        class HomeSFTP(asyncssh.SFTPServer):
            def map_path(self, path):
                return path if path.startswith(b"/") else os.path.join(home, path)

        return HomeSFTP(chan)

    def start(self):
        self._thread.start()
        async def listen():
            return await asyncssh.listen(
                "127.0.0.1", self.port, server_factory=_Auth, server_host_keys=[self.host_key],
                process_factory=self._process, sftp_factory=self._sftp,
                encoding=None if self.answer else "utf-8")  # (a stand-in gets the bytes the client sent)

        self._acceptor = asyncio.run_coroutine_threadsafe(listen(), self._loop).result(10)
        return self

    def stop(self):
        async def close():
            self._acceptor.close()  # stops listening right away
            try:  # finishing open connections may take a moment; don't wait for stragglers
                await asyncio.wait_for(self._acceptor.wait_closed(), 2)
            except asyncio.TimeoutError:
                pass
        asyncio.run_coroutine_threadsafe(close(), self._loop).result(10)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)

    def connection(self) -> str:
        """connections.yaml entry for this server (the password is stored as a secret)."""
        return (f"appserver:\n  kind: ssh\n  host: 127.0.0.1\n  port: {self.port}\n"
                f"  username: {USER}\n  password: 'secret:appserver.password'\n")
