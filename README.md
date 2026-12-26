# odyssey

项目使用 [uv](https://docs.astral.sh/uv/) 管理依赖和虚拟环境，默认使用 Python 3.12。

在项目根目录运行以下命令，uv 会根据 `uv.lock` 自动创建或同步虚拟环境，并启动程序。

```sh
uv run --locked odyssey
```

程序入口是 [`src/odyssey/__init__.py`](src/odyssey/__init__.py) 中的 `main()`。
