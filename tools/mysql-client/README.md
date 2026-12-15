# mysql-client

MySQL 工具优先使用系统 `PATH` 中的官方 `mysql` 客户端，其次使用当前目录 `bin/` 下可选的 `mysql-go` 精简版。

## 目录约定

- `tool.yaml`：tool 定义
- `run.py`：跨平台调度脚本
- `bin/mysql-go` / `bin/mysql-go.exe`：本地精简版客户端
- `my.cnf`：本地默认配置文件
- `.my.cnf.example`：示例配置

## 默认行为

- 先查找 PATH 中的 `mysql`
- 未找到时，使用 `./bin/mysql-go` 或 `./bin/mysql-go.exe`
- 如果没有显式传 `defaultsFile`，默认使用同目录的 `my.cnf`

## 安装与分发

从 Git 检出后，安装 MySQL 命令行客户端并加入 `PATH`。在启动秘书的终端运行 `mysql --version` 确认可用。

如需使用已有的 Go 备用客户端，Windows 放入 `bin/mysql-go.exe`，Linux 放入 `bin/mysql-go` 并设为可执行（`chmod +x bin/mysql-go`）。这些本地二进制由 Git 忽略。需要随桌面安装包分发时，在打包前放入对应平台的文件。

## 示例

```bash
java -jar corps.jar tool run \
  --name mysql-client \
  --args-json "{\"query\":\"SELECT 1\",\"database\":\"demo\",\"user\":\"reader\",\"tuplesOnly\":\"true\"}" \
  --confirm
```
