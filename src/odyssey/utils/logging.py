import logging
import os
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

import structlog
from structlog.dev import ConsoleRenderer
from structlog.typing import EventDict, Processor

from odyssey import APP_NAME

# 部署时可用同名环境变量覆盖默认值。console 只写 stderr，file 只写文件，
# both 同时写两处。只有启用文件输出时才会创建日志目录。
LOG_OUTPUT = "console"
LOG_DIR = "logs"
LOG_LEVEL = "INFO"

# 主日志和错误日志分别按大小轮转。
LOG_MAX_BYTES = 100 * 1024 * 1024  # 100 MiB
LOG_BACKUP_COUNT = 7


def _add_record_fields(
    _logger: object, _method_name: str, event_dict: EventDict
) -> EventDict:
    """从两种日志共有的 LogRecord 中提取文本输出需要的三个字段。"""
    # ProcessorFormatter 会为每条日志提供 _record，前两个参数由
    # structlog 的处理器接口规定，这里只需要第三个参数中的记录。
    record: logging.LogRecord = event_dict["_record"]

    # created 是记录创建时的时间戳。即使输出有延迟，也能看到事件发生的时间。
    # fromtimestamp 默认使用系统时区，日期与时间用空格分隔，秒后固定三位毫秒。
    event_dict["timestamp"] = datetime.fromtimestamp(record.created).isoformat(
        sep=" ", timespec="milliseconds"
    )
    # 沿用标准库的大写级别名。logger.exception() 的实际级别也是 ERROR。
    event_dict["level"] = record.levelname
    # 保留日志来源，例如 odyssey.main 或第三方库使用的 httpx。
    event_dict["logger"] = record.name
    return event_dict


def _text_renderer(*, colors: bool) -> ConsoleRenderer:
    """按时间、级别、来源、消息和附加字段的顺序显示日志。"""
    # structlog 的默认颜色表用小写级别名作键，转成大写以匹配 record.levelname。
    styles = ConsoleRenderer.get_default_level_styles(colors=colors)
    renderer = ConsoleRenderer(
        colors=colors,
        level_styles={name.upper(): style for name, style in styles.items()},
        # 关闭级别补齐，短级别直接显示为 [INFO]。
        pad_level=False,
        # 消息默认补齐到 30 个字符。设为 0 后附加字段紧跟在消息后面。
        pad_event_to=0,
    )

    # 复用内置列的颜色、括号和字符串转义规则，只调整显示顺序。
    # event 是消息正文。空键是必需的默认列，负责末尾的 request_id 等键值对。
    columns = {column.key: column for column in renderer.columns}
    renderer.columns = [
        columns["timestamp"],
        columns["level"],
        columns["logger"],
        columns["event"],
        columns[""],
    ]
    return renderer


def _file_handlers(formatter: logging.Formatter) -> list[RotatingFileHandler]:
    """主日志记录全部事件，错误日志额外保存 ERROR 及以上事件和异常回溯。"""
    directory = Path(os.getenv("LOG_DIR", LOG_DIR))
    max_bytes = int(os.getenv("LOG_MAX_BYTES", LOG_MAX_BYTES))
    backup_count = int(os.getenv("LOG_BACKUP_COUNT", LOG_BACKUP_COUNT))
    if max_bytes <= 0 or backup_count <= 0:
        raise ValueError("LOG_MAX_BYTES 和 LOG_BACKUP_COUNT 必须大于 0")

    directory.mkdir(parents=True, exist_ok=True)
    handlers = []
    for filename, level in (
        (f"{APP_NAME}.log", logging.NOTSET),
        ("error.log", logging.ERROR),
    ):
        handler = RotatingFileHandler(
            filename=directory / filename,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
            errors="backslashreplace",
        )
        handler.setLevel(level)
        handler.setFormatter(formatter)
        handlers.append(handler)
    return handlers


def setup_logging() -> None:
    """在应用入口统一配置 structlog 和标准库 logging。"""
    output = os.getenv("LOG_OUTPUT", LOG_OUTPUT).strip().lower()
    if output not in {"console", "file", "both"}:
        raise ValueError("LOG_OUTPUT 必须是 console、file 或 both")

    # 两条路径各执行一次这些处理器，最后由同一个 ProcessorFormatter 渲染。
    shared_processors: list[Processor] = [
        # 合并当前上下文绑定的字段，例如请求 ID。显式传入的同名字段优先。
        structlog.contextvars.merge_contextvars,
        # 只在调用方传入 stack_info=True 时记录当前调用栈。
        # logger.exception() 携带的异常回溯由 ConsoleRenderer 单独处理。
        structlog.processors.StackInfoRenderer(),
        # 将顶层字段中的 bytes 按 UTF-8 解码，无法解码的字节用替代字符显示。
        structlog.processors.UnicodeDecoder(),
    ]

    structlog.configure(
        processors=[
            # 优先按标准库 logger 的有效级别过滤，跳过不需要的格式化工作。
            structlog.stdlib.filter_by_level,
            # 支持 logger.info("Hello, %s", name) 这样的标准库参数写法。
            structlog.stdlib.PositionalArgumentsFormatter(),
            *shared_processors,
            # 必须放在最后。将结构化字段交给标准库，留到输出时再转为文本。
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        # 通过 logging.getLogger 获取底层 logger，沿用标准库的名称层级和级别。
        logger_factory=structlog.stdlib.LoggerFactory(),
        # 提供与标准库兼容的日志方法，并允许用 bind() 绑定实例字段。
        wrapper_class=structlog.stdlib.BoundLogger,
        # 首次使用后缓存包装好的 logger，因此应在第一次写日志前完成配置。
        cache_logger_on_first_use=True,
    )

    def make_formatter(*, colors: bool) -> structlog.stdlib.ProcessorFormatter:
        return structlog.stdlib.ProcessorFormatter(
            # 只有直接使用 logging 的代码需要补跑共享处理器，例如第三方库。
            foreign_pre_chain=shared_processors,
            processors=[
                # 两种来源都在这里取出时间、级别和名称。此时 _record 仍可用。
                _add_record_fields,
                # 移除内部字段 _record 和 _from_structlog，避免出现在日志中。
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                # 渲染成一行文本，异常回溯按需另起行显示。
                _text_renderer(colors=colors),
            ],
        )

    handlers: list[logging.Handler] = []
    if output in {"console", "both"} and sys.stderr is not None:
        # 标准输出留给业务结果。重定向或设置非空 NO_COLOR 时禁用终端色码。
        console = logging.StreamHandler(sys.stderr)
        colors = sys.stderr.isatty() and not os.getenv("NO_COLOR")
        console.setFormatter(make_formatter(colors=colors))
        handlers.append(console)

    if output in {"file", "both"}:
        # 两个文件共用无终端色码的文本格式，分别维护归档序号。
        handlers.extend(_file_handlers(make_formatter(colors=False)))

    logging.basicConfig(
        # 根 logger 默认接受 INFO 及以上级别，LOG_LEVEL=debug 可开启调试日志。
        level=os.getenv("LOG_LEVEL", LOG_LEVEL).strip().upper(),
        # 如果进程关闭了 stderr 且未启用文件，避免 logging 自动创建输出流。
        handlers=handlers or [logging.NullHandler()],
        # 替换并关闭根 logger 已有的处理器，避免重复输出。这会影响整个进程。
        force=True,
    )
