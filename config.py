import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Change SECRET_KEY in production: set the SECRET_KEY environment variable.
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-me")
DATABASE = os.environ.get("DATABASE", os.path.join(BASE_DIR, "database", "appointments.db"))

ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@clinic.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "Admin@123")
