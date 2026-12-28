"""What config.json must not name because it is on GitHub: data/privat.json adds private repositories to a github task.

    {"projekt": {"repos": ["me/secret"], "suggestions": ["secret: den nächsten Schritt angehen"]}}

data/ is not in git. Without the file nothing changes."""
import json
import os

FILE = "privat.json"
KEYS = ("repos", "suggestions")


def add_private(config, data_dir):
    """The config with the private lists behind its own; a typo fails at start, like one in config.json."""
    path = os.path.join(data_dir, FILE)
    try:
        with open(path, encoding="utf-8") as file:
            private = json.load(file)
    except FileNotFoundError:
        return config
    except ValueError as error:
        raise ValueError(f"data/{FILE} ist kein gültiges JSON: {error}") from None
    if not isinstance(private, dict):
        raise ValueError(f"data/{FILE} braucht Aufgaben-IDs mit {' und '.join(KEYS)}")
    tasks = [dict(task) for task in config.get("custom_tasks", [])]
    for task_id, lists in private.items():
        task = next((task for task in tasks if task["id"] == task_id and task["type"] == "github"), None)
        if task is None:
            raise ValueError(f"data/{FILE}: {task_id} ist keine github-Aufgabe in custom_tasks")
        if not isinstance(lists, dict) or set(lists) - set(KEYS) or not all(isinstance(items, list) for items in lists.values()):
            raise ValueError(f"data/{FILE}: {task_id} kennt nur die Listen {' und '.join(KEYS)}")
        for key, items in lists.items():
            # Without repos in config.json every repository counts already; a list here would shut out all others.
            if key != "repos" or task.get("repos"):
                task[key] = [*task.get(key, []), *(item for item in items if item not in task.get(key, []))]
    return {**config, "custom_tasks": tasks}
