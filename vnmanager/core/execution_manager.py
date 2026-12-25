import re
import subprocess
import threading
from core import config
from core.log_redaction import format_command
from core.logging_manager import GAME_OUTPUT_LOGGER_NAME
import logging
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)
game_output_logger = logging.getLogger(GAME_OUTPUT_LOGGER_NAME)

class ExecutionManager:

    FILTERED_PATTERNS = [
        "err:font:alloc_font_handle out of realized font handles", # Textractor million line spam
    ]

    # Terminal color codes
    ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")
    
    @staticmethod
    def _get_verbosity_env(base_env: dict) -> dict:
        """按日志级别补充环境变量，不覆盖调用方已设置的值。"""
        env = base_env.copy()
        log_level = SettingsManager().get(config.USER_CONF_LOG_LEVEL, "info").upper()

        if log_level == "DEBUG":
            env.setdefault("UMU_LOG", "1")
            env.setdefault("DXVK_LOG_LEVEL", "info")
            env.setdefault("STEAM_LINUX_RUNTIME_VERBOSE", "0")
        elif log_level in ("INFO", "WARNING"):
            env.setdefault("UMU_LOG", "0")
            env.setdefault("STEAM_LINUX_RUNTIME_VERBOSE", "0")
        elif log_level == "ERROR":
            env.setdefault("UMU_LOG", "0")
            env.setdefault("STEAM_LINUX_RUNTIME_VERBOSE", "0")
            env.setdefault("PRESSURE_VESSEL_VERBOSE", "0")
            env.setdefault("G_MESSAGES_DEBUG", "")

        return env

    @staticmethod
    def run(cmd, env, wait=True, check=True, suppress_codes=None, cwd=None, log_callback=None, detached=True, pass_fds=()):
        """
        Executes a command with automatic verbosity management.
        
        Args:
            cmd (list): Command to run.
            env (dict): Base environment.
            wait (bool): If True, blocks until finished. If False, returns Popen object.
            check (bool): If True and wait is True, raises error on non-zero exit.
            suppress_codes (list): List of exit codes to treat as success
            cwd: Sets the current directory before the child is executed (useful for some VNs)
            log_callback: 保存输出的回调；返回 True 表示已写入游戏日志，应用日志不再重复记录。
            detached: hopefully this helps
            pass_fds: File descriptors that must remain open in the child process.
        """
        if suppress_codes is None:
            suppress_codes = []

        # Apply automatic verbosity overrides
        final_env = ExecutionManager._get_verbosity_env(env)

        logger.info(f"Executing: {format_command(cmd)}")
        logger.debug(f"running in cwd {cwd}")

        # Start Process
        # We merge stderr into stdout for cleaner unified logging
        proc = subprocess.Popen(
            cmd,
            env=final_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=False,
            universal_newlines=False,
            bufsize=0,
            cwd=cwd,
            start_new_session=detached,
            pass_fds=pass_fds,
        )

        # Handle Logging (Threaded to prevent pipe clogs)
        def log_reader(pipe):
            try:
                for line in iter(pipe.readline, b''):
                    if not line:
                        continue
                    try:
                        decoded_line = line.decode('utf-8')
                    except UnicodeDecodeError:
                        # CP932 (Shift-JIS) for some wine cases
                        decoded_line = line.decode('cp932', errors='replace')

                    stripped = ExecutionManager.ANSI_ESCAPE_RE.sub("", decoded_line).strip()

                    # Filter wine logs
                    if any(pattern in stripped for pattern in ExecutionManager.FILTERED_PATTERNS):
                        continue
                    
                    in_game_log = bool(log_callback and log_callback(stripped))
                    if SettingsManager().get(config.USER_CONF_LOGS_WINE, True):
                        (game_output_logger if in_game_log else logger).info(stripped)
            except Exception as e:
                logger.error(f"Log Thread Error: {e}")
            finally:
                pipe.close()

        logger_thread = threading.Thread(target=log_reader, args=(proc.stdout,), daemon=True)
        logger_thread.start()
        proc.log_reader = logger_thread

        # Return or Wait
        if not wait:
            return proc # Returns the handle for GameRunner to track

        proc.wait()

        if check and proc.returncode != 0 and proc.returncode not in suppress_codes:
            raise subprocess.CalledProcessError(proc.returncode, cmd)

        return proc.returncode

    @staticmethod
    def wait_for_output(proc, timeout: float = 0.2) -> None:
        """等待输出读完；残留的 wineserver 会一直占着管道，所以必须限时。"""
        reader = getattr(proc, "log_reader", None)
        if reader is not None:
            reader.join(timeout)

    @staticmethod
    def run_detached(cmd, env, cwd=None, startup_grace=5, suppress_stdout=True):
        """
        Launches a fully detached.
        Catch launch failures.
        Returns the Popen object  or None ifthe process couldn't even be started.
        """
        logger.info(f"Executing (detached): {format_command(cmd)}")

        try:
            proc = subprocess.Popen(
                cmd,
                env=env,
                cwd=cwd,
                stdout=subprocess.DEVNULL if suppress_stdout else subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True
            )
        except Exception as e:
            logger.error(f"Failed to launch detached process '{format_command(cmd)}': {e}")
            return None

        def _log_output(stdout_output, stderr_output):
            if not suppress_stdout and stdout_output and stdout_output.strip():
                logger.info(f"Detached process {proc.pid} output: {stdout_output.strip()}")
            if stderr_output and stderr_output.strip():
                logger.debug(f"Detached process {proc.pid} stderr: {stderr_output.strip()}")

        try:
            stdout_output, stderr_output = proc.communicate(timeout=startup_grace)
            _log_output(stdout_output, stderr_output)

            if proc.returncode != 0:
                logger.error(f"run_detached exited during startup (exit code {proc.returncode}): {(stderr_output or '').strip()}")

        except subprocess.TimeoutExpired:
            # Still running: keep draining its pipes until it exits, which also reaps it so it doesn't stay as a zombie.
            # Only waiting would leave the pipes unread, and once one fills up the process blocks on its next write.
            def _reap():
                stdout_output, stderr_output = proc.communicate()
                _log_output(stdout_output, stderr_output)
            threading.Thread(target=_reap, daemon=True, name=f"reap-{proc.pid}").start()


        return proc