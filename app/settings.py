"""Which config applies: config.local.json holds personal settings and stays out of git, config.json is the shared one."""
import json
import os


def config_path(root):
    local = os.path.join(root, "config.local.json")
    return local if os.path.exists(local) else os.path.join(root, "config.json")


def load_config(root):
    with open(config_path(root), encoding="utf-8") as file:
        return json.load(file)
