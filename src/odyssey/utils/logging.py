import logging
import os
import sys
from datetime import datetime

import structlog
from structlog.dev import ConsoleRenderer
from structlog.typing import EventDict, Processor


def _add_record_fields(
    _logger: object, _method_name: str, event_dict: EventDict
) -> EventDict:
    """从两种日志共有的 LogRecord 中提取控制台需要的三个字段。"""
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


def _console_renderer() -> ConsoleRenderer:
    """按时间、级别、来源、消息和附加字段的顺序显示日志。"""
    # 仅在 stderr 连接终端时启用颜色，避免重定向时写入 ANSI 色码。
    # 设置非空环境变量 NO_COLOR（例如 NO_COLOR=1）也可以关闭终端颜色。
    colors = sys.stderr.isatty() and not os.getenv("NO_COLOR")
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


def setup_logging() -> None:
    """在应用入口调用一次，让 structlog 和标准库 logging 共用控制台格式。"""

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

    formatter = structlog.stdlib.ProcessorFormatter(
        # 只有直接使用 logging 的代码需要补跑共享处理器，例如第三方库。
        foreign_pre_chain=shared_processors,
        processors=[
            # 两种来源都在这里取出时间、级别和名称。此时 _record 仍可用。
            _add_record_fields,
            # 移除内部字段 _record 和 _from_structlog，避免它们出现在控制台。
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            # 最后一步将事件字典渲染成一行文本，异常回溯按需另起行显示。
            _console_renderer(),
        ],
    )
    # 日志走标准错误流，标准输出留给命令行的业务结果。
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    logging.basicConfig(
        # 根 logger 默认接受 INFO 及以上级别，LOG_LEVEL=debug 可开启调试日志。
        level=os.getenv("LOG    _LEVEL", "INFO").upper(),
        # 让传播到根 logger 的日志共用上面的输出流和格式。
        handlers=[handler],
        # 替换并关闭根 logger 已有的处理器，避免重复输出。这会影响整个进程。
        force=True,
    )
