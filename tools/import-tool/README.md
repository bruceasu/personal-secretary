# import-tool

基于 `import_tool.py` 的 CSV 导入工具，支持 PostgreSQL 和 MySQL。

## 目录约定

- `tool.yaml`：tool 定义
- `run.py`：统一入口，负责选择数据库客户端并补丁配置
- `import_tool.py`：原始导入程序
- `config.yaml`：默认配置
- `sql/`：merge SQL 模板
- `bin/`：可选的本地 Go 备用客户端
- `config/pgpass.conf`：PostgreSQL 本地口令文件
- `config/mysql.cnf`：MySQL 本地认证配置

## 默认行为

- 优先使用系统 PATH 中的原生 `psql` / `mysql`
- 如果系统中没有，则回退到当前目录 `bin/` 下的 Go 备用客户端
- 默认使用本目录中的 `config.yaml`
- wrapper 会自动把配置中的 `psql_path` / `mysql_path` 重写到当前机器可用的程序路径

## 安装与分发

从 Git 检出后，根据 `config.yaml` 中的数据库类型安装 `psql` 或 `mysql`，并加入 `PATH`。在启动秘书的终端运行 `psql --version` 或 `mysql --version` 确认所需客户端可用。

如需使用已有的 Go 备用客户端，把 Windows 的 `psql-go.exe` 或 `mysql-go.exe` 放进本目录的 `bin/`。Linux 使用无扩展名的 `psql-go` 或 `mysql-go`，并用 `chmod +x` 设置执行权限。导入工具从自己的 `bin/` 查找备用客户端。这些本地二进制由 Git 忽略。需要随桌面安装包分发时，在打包前放入对应平台的文件。

## 常见用法

扫描默认目录：

```bash
java -jar corps.jar tool run \
  --name import-tool \
  --args-json "{\"command\":\"scan\",\"dryRun\":\"true\"}" \
  --confirm
```

处理单个控制文件：

```bash
java -jar corps.jar tool run \
  --name import-tool \
  --args-json "{\"command\":\"run-one\",\"file\":\"D:/exports/demo.control.yaml\"}" \
  --confirm
```
