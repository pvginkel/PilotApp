"""The words of the tool on where the fleet's repositories sit."""

REPOSITORIES = {
    "find_repositories": (
        {
            "properties": {
                "text": {
                    "anyOf": [{"minLength": 1, "type": "string"}, {"type": "null"}],
                    "default": None,
                    "description": (
                        "A text the repository's `owner/Name` holds, case-blind,"
                        " the slash included (e.g. `recipe`, `example/recipebox`)."
                        " Omit for every repository."
                    ),
                    "title": "Text",
                }
            },
            "title": "find_repositoriesArguments",
            "type": "object",
        },
        {
            "$defs": {
                "HolderGroup": {
                    "description": (
                        "The environments of one repository that hold the repository."
                    ),
                    "properties": {
                        "repo": {
                            "description": "Their own repository, `owner/Name`",
                            "title": "Repo",
                            "type": "string",
                        },
                        "own": {
                            "description": (
                                "Whether the repository they hold is their own"
                            ),
                            "title": "Own",
                            "type": "boolean",
                        },
                        "environments": {
                            "description": "In KubeCoder's order",
                            "items": {"$ref": "#/$defs/RepositoryHolder"},
                            "title": "Environments",
                            "type": "array",
                        },
                    },
                    "required": ["repo", "own", "environments"],
                    "title": "HolderGroup",
                    "type": "object",
                },
                "IndexedRepository": {
                    "description": (
                        "A repository an environment holds, its own or one it"
                        " clones beside it."
                    ),
                    "properties": {
                        "repo": {
                            "description": (
                                "`owner/Name`, in the case of the environment that"
                                " has it as its own, else of the first that holds"
                                " it; a URL that is not GitHub's, as written"
                            ),
                            "title": "Repo",
                            "type": "string",
                        },
                        "holders": {
                            "description": (
                                "The environments that hold it, by their own"
                                " repository: the group whose own it is first,"
                                " where it has one, then the others by"
                                " repository, case-blind"
                            ),
                            "items": {"$ref": "#/$defs/HolderGroup"},
                            "title": "Holders",
                            "type": "array",
                        },
                    },
                    "required": ["repo", "holders"],
                    "title": "IndexedRepository",
                    "type": "object",
                },
                "RepositoryHolder": {
                    "description": (
                        "An environment holding a repository, and its checkout of it."
                    ),
                    "properties": {
                        "env_id": {
                            "description": "Its id, which KubeCoder's tools take",
                            "title": "Env Id",
                            "type": "string",
                        },
                        "name": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": "Its name; none where it has none",
                            "title": "Name",
                        },
                        "status": {
                            "description": (
                                "Its status in KubeCoder's words, one Pilot does"
                                " not know included"
                            ),
                            "title": "Status",
                            "type": "string",
                        },
                        "managed_by": {
                            "anyOf": [{"type": "string"}, {"type": "null"}],
                            "description": (
                                "The client that manages it, such as `pilot`;"
                                " none where none does"
                            ),
                            "title": "Managed By",
                        },
                        "dir": {
                            "description": (
                                "The checkout's folder in it, an absolute path"
                            ),
                            "title": "Dir",
                            "type": "string",
                        },
                        "shared": {
                            "description": (
                                "Whether the clone is shared, one checkout for all"
                                " of a repository's environments"
                            ),
                            "title": "Shared",
                            "type": "boolean",
                        },
                    },
                    "required": [
                        "env_id",
                        "name",
                        "status",
                        "managed_by",
                        "dir",
                        "shared",
                    ],
                    "title": "RepositoryHolder",
                    "type": "object",
                },
            },
            "description": (
                "Where each repository of the fleet sits, read from KubeCoder now."
            ),
            "properties": {
                "repositories": {
                    "description": (
                        "By name, case-blind; none where a text matches nothing"
                    ),
                    "items": {"$ref": "#/$defs/IndexedRepository"},
                    "title": "Repositories",
                    "type": "array",
                },
                "unprojectable": {
                    "description": (
                        "The ids of the environments KubeCoder could not read: a"
                        " repository not answered may sit in one of them"
                    ),
                    "items": {"type": "string"},
                    "title": "Unprojectable",
                    "type": "array",
                },
            },
            "required": ["repositories", "unprojectable"],
            "title": "RepositoryIndex",
            "type": "object",
        },
        "Find where the fleet's repositories sit, in KubeCoder's environments:"
        " every repository an environment holds, its own or one its"
        " `.kubecoder/config.yaml` clones beside it, once by `owner/Name`,"
        " compared case-blind, in name order. Use it to learn which environments"
        " hold a repository and at which folder, rather than from memory: where"
        " to place work on it, or where to read it. Returns `{repositories,"
        " unprojectable}`: a repository's `holders` are the environments that"
        " hold it, grouped by their own repository, the group whose own it is"
        " first, its `own` true, then the others by name; each environment, in"
        " KubeCoder's order, has its `env_id`, its `name`, its `status` in"
        " KubeCoder's words, `managed_by`, the client that manages it, `dir`, the"
        " checkout's folder there, and `shared`, whether the clone is shared."
        " With `text`, the repositories whose `owner/Name` holds it, case-blind,"
        " each with all its holders; a text that matches nothing answers none."
        " `unprojectable` lists the ids of the environments KubeCoder could not"
        " read, in every answer: a repository not answered may sit in one of"
        " them. Each call reads KubeCoder's environments then and keeps nothing:"
        " a stopped environment is listed, a deleted one is gone. When KubeCoder"
        " does not answer, the call fails with the reason and nothing old is"
        " answered; a Pilot with no KubeCoder configured refuses the same way.",
    ),
}
