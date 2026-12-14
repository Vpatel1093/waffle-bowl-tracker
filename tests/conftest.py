import os

# Keep tests off any local Redis named in .env (load_dotenv does not override).
os.environ["REDIS_URL"] = ""
