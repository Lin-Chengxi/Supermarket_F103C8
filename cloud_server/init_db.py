"""独立数据库初始化脚本：创建表结构、WAL 模式与查询索引。"""

import os
from database import CloudDatabase


def main() -> None:
    default_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "security_cloud.db")
    db_path = os.environ.get("SECURITY_DB_PATH", default_path)
    db = CloudDatabase(db_path)
    print(f"[OK] SQLite database initialized at: {db.db_path}")


if __name__ == "__main__":
    main()
