import json
import os

default_config = {"prefix": ";", "token": "", "default_server": "default"}

# Secrets are read from these environment variables first; config.json is the fallback
TOKEN_ENV = "DISCORD_TOKEN"
MODIO_KEY_ENV = "MODIO_API_KEY"


class Config:
    def __init__(self, filename="config.json"):
        self.filename = filename
        self.config = {}
        if not os.path.isfile(filename):
            with open(filename, "w") as file:
                json.dump(default_config, file)
        with open(filename) as file:
            self.config = json.load(file)
        self.prefix = self.config.get("prefix", default_config.get("prefix"))
        self.token = os.environ.get(TOKEN_ENV) or self.config.get("token", default_config.get("token"))
        self.apiPATH = self.config.get("apiPATH", default_config.get("apiPATH"))
        self.pav_push_URL = self.config.get("pav_push_URL", default_config.get("pav_push_URL"))
        self.apiKEY = os.environ.get(MODIO_KEY_ENV) or self.config.get(
            "apiKEY", default_config.get("apiKEY")
        )
        self.default_server = self.config.get(
            "default_server", default_config.get("default_server")
        )

    def store(self):
        # Write back every key from the file, not just prefix and token.
        # A token that came from the environment is never written to disk.
        self.config["prefix"] = self.prefix
        if not os.environ.get(TOKEN_ENV):
            self.config["token"] = self.token
        with open(self.filename, "w") as file:
            json.dump(self.config, file)
