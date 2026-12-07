import os
import pymysql
from django.core.management.base import BaseCommand
from dotenv import load_dotenv


class Command(BaseCommand):
    help = 'Creates the configured MySQL database (UTF8MB4) if it does not exist yet.'

    def handle(self, *args, **options):
        load_dotenv()
        db_name = os.getenv('DB_NAME', 'synentry_db')
        db_user = os.getenv('DB_USER', 'root')
        db_password = os.getenv('DB_PASSWORD', '')
        db_host = os.getenv('DB_HOST', '127.0.0.1')
        db_port = int(os.getenv('DB_PORT', '3306'))

        conn = pymysql.connect(
            host=db_host,
            port=db_port,
            user=db_user,
            password=db_password,
            charset='utf8mb4',
        )
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                )
            conn.commit()
            self.stdout.write(
                self.style.SUCCESS(f"MySQL database '{db_name}' is ready on {db_host}:{db_port}!")
            )
        finally:
            conn.close()

