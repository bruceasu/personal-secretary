# pgsql-client

PostgreSQL 工具优先使用系统 `PATH` 中的官方 `psql` 客户端，其次使用当前目录 `bin/` 下可选的 `psql-go` 精简版。

## 目录约定

- `tool.yaml`：tool 定义
- `run.py`：跨平台调度脚本
- `bin/psql-go` / `bin/psql-go.exe`：本地精简版客户端
- `pgpass.conf`：本地默认口令文件

## 默认行为

- 先查找 PATH 中的 `psql`
- 未找到时，使用 `./bin/psql-go` 或 `./bin/psql-go.exe`
- 如果没有显式传 `passFile`，默认使用同目录的 `pgpass.conf`

## 安装与分发

从 Git 检出后，安装 PostgreSQL 命令行客户端并加入 `PATH`。在启动秘书的终端运行 `psql --version` 确认可用。

如需使用已有的 Go 备用客户端，Windows 放入 `bin/psql-go.exe`，Linux 放入 `bin/psql-go` 并设为可执行（`chmod +x bin/psql-go`）。这些本地二进制由 Git 忽略。需要随桌面安装包分发时，在打包前放入对应平台的文件。

## 示例

```bash
java -jar corps.jar tool run \
  --name pgsql-client \
  --args-json "{\"query\":\"SELECT 1\",\"database\":\"demo\",\"user\":\"reader\",\"tuplesOnly\":\"true\"}" \
  --confirm
```
