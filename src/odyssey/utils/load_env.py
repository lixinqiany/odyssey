from dotenv import load_dotenv

from odyssey.config import PROJECT_ROOT


def load_env() -> None:
    """从项目根目录加载 .env，保留进程中已设置的环境变量。"""
    load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)
