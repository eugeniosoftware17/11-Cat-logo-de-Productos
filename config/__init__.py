# Conector de MySQL: mysqlclient. Si el servidor no lo puede instalar, se usa PyMySQL
try:
    import MySQLdb  # noqa: F401
except ImportError:
    import pymysql

    pymysql.install_as_MySQLdb()
