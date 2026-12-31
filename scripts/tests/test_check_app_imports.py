"""The check of what each app takes from outside its folder
(`scripts/check-app-imports.py`), on an invented repository: each kind of crossing is
refused, in each direction, in Python and in TypeScript, and each allowed use is
passed. And the lint of every component of an app's runs it."""

from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from scripts.tests.planted import FILES, LIST, lock, plant, python, typescript
from scripts.tests.support import ROOT, load, run

Refused = Callable[..., list[str]]

CHECK = "scripts/check-app-imports.py"


@pytest.fixture
def refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> Refused:
    """What the check refuses in a folder of the invented repository with these files
    in it: a line for each, with no line of the rule after them."""

    def check(files: dict[str, str] | None = None, folder: str = "") -> list[str]:
        root = plant(tmp_path, files)
        script = load("check-app-imports", monkeypatch)
        status = run(script, monkeypatch, str(root / folder))
        faults, _, rule = capsys.readouterr().out.partition("\n\n")
        assert (status == 1) == rule.startswith("An app takes from outside")
        return faults.splitlines() if status else []

    return check


MARKET = "apps/market/backend/app/stalls.py"
HARBOUR = "apps/harbour/backend/app/berths.py"
MARKET_TS = "apps/market/frontend/src/lib/stalls.ts"
HARBOUR_TS = "apps/harbour/frontend/src/lib/berths.ts"
ROPES = "libs/python/ropes/src/ropes/coil.py"
TIDES = "apps/harbour/libs/python/tides/src/tides/high.py"
SAILS = "libs/react/sails/src/hoist.ts"
FLAGS = "apps/harbour/libs/react/flags/src/raise.ts"


def _unnamed(taken: str, where: str, manifest: str) -> str:
    return (
        f"imports {taken}, which is in {where}, and no dependency in the project's "
        f"{manifest} leads to it"
    )


def test_what_may_be_taken_and_is_named_is_passed(refused: Refused) -> None:
    # A top-level library and one of an app that the market depends on, in both
    # languages, a library that takes another, and an app's own packages.
    assert refused() == []


@pytest.mark.parametrize(
    ("file", "code", "taken", "where"),
    [
        # Another app's code, in each direction.
        (MARKET, "import pilots.log", "pilots", "apps/harbour/backend, no library"),
        (HARBOUR, "from scales import a", "scales", "apps/market/backend, no library"),
        (
            MARKET,
            "import harbour_watch",
            "harbour_watch",
            "apps/harbour/watch, no library",
        ),
        (
            MARKET,
            "from knots import tie",
            "knots",
            "apps/harbour/backend/packages/knots, no library",
        ),
        # A library that the project doesn't name: a top-level one, one it may take
        # from another app, and one that is there through another library.
        (MARKET, "import lanterns", "lanterns", "libs/python/lanterns"),
        (MARKET, "from ropes import coil", "ropes", "libs/python/ropes"),
        (HARBOUR, "import threads", "threads", "libs/python/threads"),
        (
            "apps/market/frontend/icons.py",
            "import tides",
            "tides",
            "apps/harbour/libs/python/tides",
        ),
        # A library is held to it as an app is, and takes nothing of its app's.
        (ROPES, "import tides", "tides", "apps/harbour/libs/python/tides"),
        (ROPES, "import pilots", "pilots", "apps/harbour/backend, no library"),
        (TIDES, "import pilots", "pilots", "apps/harbour/backend, no library"),
        (TIDES, "import threads", "threads", "libs/python/threads"),
    ],
)
def test_python_that_no_dependency_leads_to_is_refused_by_its_name(
    refused: Refused, file: str, code: str, taken: str, where: str
) -> None:
    fault = _unnamed(taken, where, "pyproject.toml")

    assert refused({file: f"\n{code}\n"}) == [f"{file}:2: {fault}"]


@pytest.mark.parametrize(
    "code",
    [
        "def f():\n    from ropes.knot import tie",
        "if TYPE_CHECKING:\n    import ropes as r",
        "import json\nimport_module('ropes.knot')",
        "import json\n__import__('ropes')",
    ],
)
def test_an_import_in_python_counts_however_it_is_written(
    refused: Refused, code: str
) -> None:
    fault = _unnamed("ropes", "libs/python/ropes", "pyproject.toml")

    assert refused({MARKET: code}) == [f"{MARKET}:2: {fault}"]


@pytest.mark.parametrize(
    ("file", "code", "taken", "where"),
    [
        (
            MARKET_TS,
            "import a from 'harbour/a'",
            "harbour",
            "apps/harbour/frontend, no library",
        ),
        (HARBOUR_TS, "import 'market'", "market", "apps/market/frontend, no library"),
        (MARKET_TS, "import { a } from 'sails'", "sails", "libs/react/sails"),
        (MARKET_TS, "import { a } from 'buoys/bell'", "buoys", "libs/react/buoys"),
        (HARBOUR_TS, "import '@harbour/flags/x'", None, None),
        (
            SAILS,
            "import '@harbour/flags'",
            "@harbour/flags",
            "apps/harbour/libs/react/flags",
        ),
        (FLAGS, "import 'harbour'", "harbour", "apps/harbour/frontend, no library"),
        (FLAGS, "import 'canvas'", "canvas", "libs/react/canvas"),
        (
            "apps/market/frontend/src/a.css",
            '@import "sails/a.css";',
            "sails",
            "libs/react/sails",
        ),
    ],
)
def test_typescript_that_no_dependency_leads_to_is_refused_by_its_name(
    refused: Refused, file: str, code: str, taken: str | None, where: str | None
) -> None:
    # An app's own library is in its folder, so that the app need not name it.
    fault = _unnamed(taken, where, "package.json") if taken and where else None

    assert refused({file: f"\n{code}\n"}) == ([f"{file}:2: {fault}"] if fault else [])


OUT = "../../../../../libs/react/sails/src"
"""From where the invented TypeScript stands to a library that the app may take."""


@pytest.mark.parametrize(
    "code",
    [
        "import a from 'PATH'",
        "import type { A } from 'PATH'",
        "import 'PATH'",
        "export * from 'PATH'",
        "export { a } from 'PATH'",
        "import a = require('PATH')",
        "const a = require('PATH')",
        "const a = await import(/* lazy */ 'PATH')",
        "const a = await import(`PATH/${name}.ts`)",
        "const a = await import('PATH/' + name + '.ts')",
        "type A = import('PATH').A",
        "type A = typeof import('PATH')",
        "const a = import.meta.glob('PATH/*.ts')",
        "const a = import.meta.glob(['./a.ts', 'PATH/*.ts'], { eager: true })",
        "const a = import.meta.glob('./*.ts', { base: 'PATH' })",
        "new Worker(new URL('PATH/worker.ts', import.meta.url))",
        '/// <reference path="PATH/a.d.ts" />',
        "import a from 'PATH/a.svg?raw'",
    ],
)
@pytest.mark.parametrize("ending", ["ts", "tsx"])
def test_an_import_by_a_path_out_of_the_app_is_refused_however_it_is_written(
    refused: Refused, code: str, ending: str
) -> None:
    # A library that the frontend names in its package.json, and one it doesn't.
    file = f"apps/harbour/frontend/src/lib/berths.{ending}"
    for path in (OUT, OUT.replace("sails", "buoys")):
        faults = refused({file: f"\n{code.replace('PATH', path)}\n"})

        assert len(faults) == 1
        assert faults[0].startswith(f"{file}:2: imports {path}")
        assert faults[0].endswith("a path that leaves apps/harbour")


@pytest.mark.parametrize(
    ("file", "path", "left"),
    [
        (MARKET_TS, "../../../../harbour/frontend/src/main", "apps/market"),
        (MARKET_TS, "../../../../harbour/libs/react/flags/src", "apps/market"),
        (HARBOUR_TS, "../../../../market/frontend/src/main", "apps/harbour"),
        (SAILS, "../../canvas/src", "libs/react/sails"),
        (SAILS, "../../../../apps/market/frontend/src/main", "libs/react/sails"),
        (FLAGS, "../../../../frontend/src/main", "apps/harbour/libs/react/flags"),
        (MARKET_TS, "@/../../../harbour/frontend/src/main", "@"),
        (MARKET_TS, "@harbour/flags/../../../../x", "@harbour"),
    ],
)
def test_a_path_is_refused_wherever_it_leads(
    refused: Refused, file: str, path: str, left: str
) -> None:
    faults = refused({file: f"import '{path}'\n"})

    assert faults == [f"{file}:1: imports {path}, a path that leaves {left}"]


@pytest.mark.parametrize(
    "code",
    [
        '@import "PATH";',
        "@import url('PATH');",
        "@import 'PATH' layer(base);",
        '@plugin "PATH";',
        '@config "PATH";',
        '@reference "PATH";',
        '@source "PATH";',
        '@source not "PATH";',
        '@import "tailwindcss" source("PATH");',
        "p { background: url(PATH) }",
    ],
)
def test_a_stylesheet_imports_as_code_does(refused: Refused, code: str) -> None:
    file = "apps/harbour/frontend/src/styles/theme.css"
    path = f"{OUT}/theme.css"

    faults = refused({file: f"/* @import '../x'; */\n{code.replace('PATH', path)}\n"})

    assert faults == [f"{file}:2: imports {path}, a path that leaves apps/harbour"]


def test_a_page_imports_as_code_does(refused: Refused) -> None:
    page = "apps/market/frontend/index.html"
    path = "../../../libs/react/sails/src/index.ts"
    text = (
        '<!-- <script src="../../../a.ts"></script> -->\n'
        '<link rel="icon" href="/favicon.png">\n'
        f'<script type="module" src="{path}"></script>\n'
    )

    assert refused({page: text}) == [
        f"{page}:3: imports {path}, a path that leaves apps/market"
    ]


@pytest.mark.parametrize(
    ("code", "what"),
    [
        ("import sys\nsys.path.insert(0, x)", "sys.path"),
        ("import os\nfrom sys import path", "sys.path"),
        ("import runpy\nrunpy.run_path(x)", "runpy.run_path"),
        ("import site\nsite.addsitedir(x)", "site.addsitedir"),
        (
            "from importlib import util\nutil.spec_from_file_location('a', x)",
            "util.spec_from_file_location",
        ),
        (
            "import os\nfrom importlib.machinery import SourceFileLoader",
            "importlib.machinery.SourceFileLoader",
        ),
        (
            "def test(monkeypatch):\n    monkeypatch.syspath_prepend(x)",
            "monkeypatch.syspath_prepend",
        ),
    ],
)
def test_python_that_loads_code_by_a_path_is_refused(
    refused: Refused, code: str, what: str
) -> None:
    assert refused({MARKET: code}) == [f"{MARKET}:2: {what} takes code by a path"]


@pytest.mark.parametrize(
    ("code", "what"),
    [
        (
            "from ....harbour.backend import app",
            "a relative import that leaves apps/market",
        ),
        (
            "import apps.harbour.backend.app",
            "imports apps.harbour.backend.app, by its place in the repository",
        ),
        (
            "from libs.python import ropes",
            "imports libs.python, by its place in the repository",
        ),
    ],
)
def test_python_that_goes_by_the_repositorys_folders_is_refused(
    refused: Refused, code: str, what: str
) -> None:
    assert refused({MARKET: code}) == [f"{MARKET}:1: {what}"]


NO_LIBRARY = "which is no library"


@pytest.mark.parametrize(
    ("manifest", "name", "path", "leads", "why"),
    [
        # Another app's code, in each direction.
        (
            "apps/market/backend",
            "pilots",
            "../../harbour/backend",
            "apps/harbour/backend",
            NO_LIBRARY,
        ),
        (
            "apps/market/backend",
            "knots",
            "../../harbour/backend/packages/knots",
            "apps/harbour/backend/packages/knots",
            NO_LIBRARY,
        ),
        (
            "apps/harbour/backend",
            "market",
            "../../market/backend",
            "apps/market/backend",
            NO_LIBRARY,
        ),
        # A library of an app that this one doesn't depend on.
        (
            "apps/harbour/backend",
            "prices",
            "../../market/libs/python/prices",
            "apps/market/libs/python/prices",
            "a library of market, on which harbour does not depend",
        ),
        # Top-level libraries take from no app, and an app's as the app may.
        (
            "libs/python/ropes",
            "tides",
            "../../../apps/harbour/libs/python/tides",
            "apps/harbour/libs/python/tides",
            "a library of harbour, and a top-level library takes from no app",
        ),
        (
            "libs/python/ropes",
            "harbour",
            "../../../apps/harbour/backend",
            "apps/harbour/backend",
            NO_LIBRARY,
        ),
        (
            "apps/harbour/libs/python/tides",
            "harbour",
            "../../../backend",
            "apps/harbour/backend",
            NO_LIBRARY,
        ),
        (
            "apps/harbour/libs/python/tides",
            "prices",
            "../../../../market/libs/python/prices",
            "apps/market/libs/python/prices",
            "a library of market, on which harbour does not depend",
        ),
        # What is in no app and no library.
        ("apps/harbour/backend", "pilot-workspace", "../../..", ".", NO_LIBRARY),
        ("apps/harbour/backend", "stray", "../../../libs", "libs", NO_LIBRARY),
    ],
)
@pytest.mark.parametrize("language", ["python", "typescript"])
def test_a_dependency_by_a_path_on_what_may_not_be_taken_is_refused(
    refused: Refused,
    language: str,
    manifest: str,
    name: str,
    path: str,
    leads: str,
    why: str,
) -> None:
    written = {
        "python": ("pyproject.toml", python("a", {name: path})),
        "typescript": ("package.json", typescript("a", {name: f"file:{path}"})),
    }[language]
    file = f"{manifest}/{written[0]}"
    files = {
        "apps/market/libs/python/prices/pyproject.toml": python("prices"),
        file: written[1],
    }

    # The code that the changed manifest no longer names a library for is refused
    # as well.
    faults = [each for each in refused(files) if each.startswith(f"{file}:")]

    assert len(faults) == 1
    line, _, what = faults[0].removeprefix(f"{file}:").partition(": ")
    assert what == f"{name} leads to {leads}, {why}"
    assert name in written[1].splitlines()[int(line) - 1]


def test_a_library_may_take_one_of_the_same_apps_and_a_top_level_one(
    refused: Refused,
) -> None:
    folder = "apps/market/libs/python/prices"
    files = {
        f"{folder}/pyproject.toml": python(
            "prices",
            {
                "coins": "../coins",
                "threads": "../../../../../libs/python/threads",
                "tides": "../../../../harbour/libs/python/tides",
            },
        ),
        f"{folder}/src/prices/__init__.py": "import coins, threads, tides\n",
        "apps/market/libs/python/coins/pyproject.toml": python("coins"),
        "apps/market/libs/python/coins/src/coins/__init__.py": "",
    }

    assert refused(files) == []


def test_a_library_that_the_lock_file_leads_to_is_named(
    refused: Refused, tmp_path: Path
) -> None:
    manifest = "apps/harbour/backend/pyproject.toml"
    ropes = "../../../libs/python/ropes"
    code = {
        HARBOUR: "import ropes, threads\n",
        "apps/harbour/watch/pyproject.toml": python("harbour-watch"),
    }

    # Both are in the lock file, and only the second time in the project's names.
    refused(code | {manifest: python("harbour", {"ropes": ropes})})
    lock(tmp_path, "apps/harbour/backend")
    unnamed = refused(code | {manifest: python("harbour", {"ropes": ropes})})
    named = refused(
        code | {manifest: python("harbour", {"ropes": ropes, "threads": ""})}
    )

    fault = _unnamed("threads", "libs/python/threads", "pyproject.toml")
    assert unnamed == [f"{HARBOUR}:1: {fault}"]
    assert named == []


SETTINGS = {
    "pyproject.toml, pytest's search path": (
        "apps/market/backend/pyproject.toml",
        FILES["apps/market/backend/pyproject.toml"]
        + '[tool.pytest.ini_options]\npythonpath = ["PATH"]\n',
        "../../../libs/python/ropes/src",
    ),
    "pyproject.toml, what the wheel holds": (
        "apps/market/backend/pyproject.toml",
        FILES["apps/market/backend/pyproject.toml"]
        + '[tool.hatch.build.targets.wheel.force-include]\n"PATH" = "ropes"\n',
        "../../../libs/python/ropes/src/ropes",
    ),
    "an .ini file": (
        "apps/market/backend/alembic.ini",
        "[alembic]\n# prepend_sys_path = ../../../x\nprepend_sys_path = .:PATH\n",
        "../../harbour/backend",
    ),
    "an .ini file, from its own folder": (
        "apps/market/backend/alembic.ini",
        "[alembic]\nprepend_sys_path = %(here)s/PATH\n",
        "../../harbour/backend",
    ),
    "package.json": (
        "apps/market/frontend/package.json",
        typescript(
            "market",
            {"@harbour/flags": "file:../../harbour/libs/react/flags"},
            imports={"#sails/*": "PATH"},
        ),
        "../../../libs/react/sails/src/*",
    ),
    "tsconfig.json, an alias": (
        "apps/market/frontend/tsconfig.app.json",
        '{\n  /* "../../../x" */ "compilerOptions": {\n    "baseUrl": ".",\n'
        '    "paths": { "@/*": ["./src/*"], "sails": ["PATH"], },\n  },\n}\n',
        "../../../libs/react/sails/src",
    ),
    "tsconfig.json, an alias from another folder": (
        "apps/market/frontend/tsconfig.json",
        '{ "compilerOptions": { "baseUrl": "..", "paths": { "a": ["PATH"] } } }',
        "../harbour/frontend/src",
    ),
    "tsconfig.json, what it takes in": (
        "apps/market/frontend/tsconfig.json",
        '{ "include": ["src", "PATH"] }',
        "../../harbour/frontend/src",
    ),
    "Vite's alias": (
        "apps/market/frontend/vite.config.ts",
        "export default { resolve: { alias: { sails: 'PATH' } } }\n",
        "../../../libs/react/sails/src",
    ),
    "Vite's alias, resolved": (
        "apps/market/frontend/vite-aliases.ts",
        "export const sails = path.resolve(__dirname, 'PATH')\n",
        "../../../libs/react/sails/src",
    ),
    "Vite's alias, in a template": (
        "apps/market/frontend/vite.config.mjs",
        "const sails = `${import.meta.dirname}/PATH`\n",
        "../../../libs/react/sails/src",
    ),
    "go.mod": (
        "apps/market/porter/go.mod",
        "module example.com/porter\n\nreplace example.com/pilots => PATH\n",
        "../../harbour/pilots",
    ),
    "pnpm-workspace.yaml": (
        "apps/market/frontend/pnpm-workspace.yaml",
        "overrides:\n  sails: link:PATH\n",
        "../../../libs/react/sails",
    ),
}


@pytest.mark.parametrize("setting", SETTINGS)
def test_a_path_out_in_a_projects_settings_is_refused(
    refused: Refused, setting: str
) -> None:
    file, text, path = SETTINGS[setting]
    written = text.replace("PATH", path)
    at = next(n for n, line in enumerate(written.splitlines(), 1) if path in line)

    faults = refused({file: written})

    assert len(faults) == 1
    assert faults[0].startswith(f"{file}:{at}: the path ")
    assert faults[0].endswith(f"{path} leaves apps/market")


def test_a_path_that_is_made_of_several_is_judged_whole(refused: Refused) -> None:
    file = "apps/market/frontend/vite.config.ts"
    out = "resolve(__dirname, '..', '..', '..', 'libs')"
    inside = "resolve(__dirname, '../..', 'market', 'shared')"

    faults = refused({file: f"const a = {inside}\nconst b = {out}\n"})

    assert faults == [f"{file}:2: the path ../../../libs leaves apps/market"]


def test_a_link_out_of_the_app_is_refused(refused: Refused, tmp_path: Path) -> None:
    source = tmp_path / "apps/market/frontend/src"
    source.mkdir(parents=True)
    (source / "sails").symlink_to("../../../../libs/react/sails/src")
    (source / "prices").symlink_to("../../backend/app")

    link = (
        "apps/market/frontend/src/sails:1: a link to ../../../../libs/react/sails/src"
    )
    assert refused() == [f"{link}, which leaves apps/market"]


DOCKERFILE = "apps/market/backend/Dockerfile"
FROM_THE_ROOT = {f"{DOCKERFILE}.dockerignore": "*\n"}


@pytest.mark.parametrize(
    "copied",
    [
        "COPY apps/market/backend/pyproject.toml apps/market/backend/uv.lock ./",
        "COPY --chown=1000 /apps/market/backend/app /app/app",
        # A library of the harbour's, and one that is there through it.
        "COPY apps/harbour/libs/python/tides /src/apps/harbour/libs/python/tides",
        "COPY libs/python/threads/src /src/libs/python/threads/src",
        "COPY --from=build /out/market /app/market",
        "ADD https://example.com/scales.tgz /tmp/",
        "# COPY apps/harbour/backend/app /app/harbour",
    ],
)
def test_an_image_may_copy_from_its_app_and_the_libraries_that_it_uses(
    refused: Refused, copied: str
) -> None:
    assert refused({DOCKERFILE: f"FROM scratch\n{copied}\n"} | FROM_THE_ROOT) == []


@pytest.mark.parametrize(
    ("copied", "source"),
    [
        ("COPY apps/harbour/backend/app /app/harbour", "apps/harbour/backend/app"),
        # The market uses no lanterns, and a folder of several libraries has them.
        ("COPY libs/python/lanterns /src/lanterns", "libs/python/lanterns"),
        ("COPY libs/python /src/libs/python", "libs/python"),
        ("COPY tools/scales.py /app/", "tools/scales.py"),
        ("COPY . .", "."),
        (
            "COPY apps/market/backend/app \\\n  apps/market/../harbour/watch \\\n  /app/",
            "apps/market/../harbour/watch",
        ),
        ('COPY ["apps/market/backend/app", "README.md", "/app/"]', "README.md"),
        ("ADD --chmod=644 README.md /app/", "README.md"),
        ("  copy README.md /app/", "README.md"),
    ],
)
def test_an_image_that_copies_from_anywhere_else_is_refused(
    refused: Refused, copied: str, source: str
) -> None:
    files = {DOCKERFILE: f"FROM scratch\n{copied}\n"} | FROM_THE_ROOT

    assert refused(files) == [
        f"{DOCKERFILE}:2: copies {source}, which is not in apps/market nor in a"
        " library that it uses"
    ]


def test_an_image_whose_context_is_its_own_folder_names_its_paths_from_there(
    refused: Refused,
) -> None:
    assert refused({DOCKERFILE: "FROM scratch\nCOPY app libs ./\nCOPY . .\n"}) == []


def test_what_an_app_does_within_its_own_folder_is_passed(refused: Refused) -> None:
    files = {
        # Its own packages unnamed, another project of its own by a path, and a file
        # of the repository's that a test reads.
        HARBOUR: "import knots, harbour_watch, pilots, app\nfrom . import a\n",
        "apps/harbour/watch/src/harbour_watch/a.py": "import tests.b\nimport knots\n",
        "apps/harbour/watch/tests/b.py": "open('../../../.kubecoder/project.yaml')\n",
        HARBOUR_TS: (
            "import '../../../backend/states.json'\n"
            "import a from '@/lib/../main'\n"
            "import '../../../libs/react/flags/src'\n"
            "readFileSync(join(HERE, '../../../../../.kubecoder/project.yaml'))\n"
            "// Taken from '../../../../../libs/react/sails'\n"
        ),
        "apps/harbour/frontend/vite.config.ts": "resolve(__dirname, '../backend')\n",
        "apps/harbour/frontend/tsconfig.json": '{ "include": ["../backend/api"] }',
        "apps/harbour/docs/index.html": '<a href="../../../docs/a.html">A</a>\n',
    }

    assert refused(files) == []


def test_a_package_that_has_a_modules_name_is_the_projects_own(
    refused: Refused,
) -> None:
    # Each app has an `app`, and a library its own `tests`, in no package.
    files = {
        "apps/harbour/backend/tests/__init__.py": "",
        "libs/python/ropes/tests/test_coil.py": "from tests.support import coil\n",
        "libs/python/ropes/tests/support.py": "coil = 1\n",
        MARKET: "import app.stalls\nfrom tides import high\n",
    }

    assert refused(files) == []


def test_a_component_is_checked_by_its_own_folder(refused: Refused) -> None:
    files = {MARKET: "import ropes\n", MARKET_TS: "import 'sails'\n"}

    assert len(refused(files)) == 2
    assert [each.split(":")[0] for each in refused(files, "apps/market/backend")] == [
        MARKET
    ]
    assert refused(files, "apps/harbour/backend") == []


@pytest.mark.parametrize(
    ("listed", "faults"),
    [
        ("harbour = []", ["market is an app of apps/ and has no line"]),
        ('harbour = ["quay"]\nmarket = []', ["quay is no app of apps/"]),
        ("harbour = []\nmarket = []\nquay = []", ["quay is no app of apps/"]),
        (
            'harbour = ["market"]\nmarket = ["harbour"]',
            [
                f"{app} depends on itself, through the lines of the list"
                for app in ("harbour", "market")
            ],
        ),
    ],
)
def test_the_list_of_what_each_app_depends_on_is_held_to_the_apps(
    refused: Refused, listed: str, faults: list[str]
) -> None:
    assert refused({LIST: listed}) == [f"{LIST}: {each}" for each in faults]


def test_an_app_takes_from_another_only_where_the_list_says_that_it_depends_on_it(
    refused: Refused,
) -> None:
    backend, frontend = "apps/market/backend", "apps/market/frontend"
    why = "a library of harbour, on which market does not depend"

    assert refused({LIST: "harbour = []\nmarket = []\n"}) == [
        f"{backend}/pyproject.toml:12: tides leads to apps/harbour/libs/python/tides, {why}",
        f"{frontend}/package.json:8: @harbour/flags leads to "
        f"apps/harbour/libs/react/flags, {why}",
    ]


# The harbour's page has one folder that takes the market's awnings, though the harbour
# depends on no app, and the market on it.
ALCOVE = "apps/harbour/frontend/src/alcove"
EXCEPTION = f"""\
harbour = []
market = ["harbour"]
[exceptions]
"{ALCOVE}" = "apps/market/libs/react/awnings"
"""
AWNINGS = {
    LIST: EXCEPTION,
    "apps/market/libs/react/awnings/package.json": typescript("awnings"),
    "apps/market/libs/react/awnings/src/index.ts": "export const shade = 1\n",
    "apps/market/libs/react/signs/package.json": typescript("signs"),
    "apps/harbour/frontend/package.json": typescript(
        "harbour",
        {
            "awnings": "file:../../market/libs/react/awnings",
            "sails": "file:../../../libs/react/sails",
        },
    ),
}


def test_the_folder_of_an_exception_takes_its_library(refused: Refused) -> None:
    # That is no line of the harbour's on the market, which would close a circle.
    files = {
        f"{ALCOVE}/shade.tsx": "import { shade } from 'awnings'\n",
        f"{ALCOVE}/deep/shade.test.ts": "import type { Shade } from 'awnings/testing'\n",
        f"{ALCOVE}/alcove.css": '@import "awnings/styles.css";\n',
    }

    assert refused(AWNINGS | files) == []


@pytest.mark.parametrize(
    ("file", "code"),
    [
        (HARBOUR_TS, "import { shade } from 'awnings'"),
        ("apps/harbour/frontend/src/alcoves/a.ts", "import 'awnings'"),
        ("apps/harbour/frontend/src/index.css", '@import "awnings/styles.css";'),
        ("apps/harbour/frontend/vite.config.ts", "import 'awnings/settings'"),
    ],
)
def test_an_exceptions_library_is_refused_anywhere_else_in_the_app(
    refused: Refused, file: str, code: str
) -> None:
    fault = f"imports awnings, which {ALCOVE} alone may take"

    assert refused(AWNINGS | {file: f"{code}\n"}) == [f"{file}:1: {fault}"]


def test_an_exception_is_of_one_library_and_for_the_one_project(
    refused: Refused,
) -> None:
    page = "apps/harbour/frontend/package.json"
    flags = "apps/harbour/libs/react/flags/package.json"
    files = {
        page: typescript(
            "harbour",
            {
                "signs": "file:../../market/libs/react/signs",
                "sails": "file:../../../libs/react/sails",
            },
        ),
        flags: typescript(
            "@harbour/flags",
            {
                "awnings": "file:../../../../market/libs/react/awnings",
                "sails": "file:../../../../../libs/react/sails",
            },
        ),
        f"{ALCOVE}/signs.ts": "import 'signs'\n",
    }
    why = "a library of market, on which harbour does not depend"

    assert refused(AWNINGS | files) == [
        f"{page}:8: signs leads to apps/market/libs/react/signs, {why}",
        f"{flags}:8: awnings leads to apps/market/libs/react/awnings, {why}",
    ]


def test_an_exception_holds_for_python_too(refused: Refused) -> None:
    backend = "apps/harbour/backend"
    files = {
        LIST: EXCEPTION.replace("frontend/src", "backend/app").replace(
            "react", "python"
        ),
        "apps/market/libs/python/awnings/pyproject.toml": python("awnings"),
        "apps/market/libs/python/awnings/src/awnings/__init__.py": "",
        f"{backend}/pyproject.toml": python(
            "harbour",
            {
                "awnings": "../../market/libs/python/awnings",
                "ropes": "../../../libs/python/ropes",
                "knots": "packages/knots",
            },
            {"harbour-watch": "../watch"},
        ),
        f"{backend}/app/alcove/shade.py": "from awnings import shade\n",
    }

    assert refused(files) == []
    assert refused(files | {HARBOUR: "import awnings\n"}) == [
        f"{HARBOUR}:1: imports awnings, which {backend}/app/alcove alone may take"
    ]


def test_the_lint_of_an_apps_every_component_runs_the_check_on_its_folder() -> None:
    settings = yaml.safe_load((ROOT / ".kubecoder" / "project.yaml").read_text())
    checked: dict[str, list[str]] = {}
    for name, made in settings["projects"].items():
        # The check reads no docs folder.
        if name.startswith("docs:"):
            continue
        # A second component of a folder, as the frontend's unit suite, has no lint.
        runs = checked.setdefault(made.get("cwd", "."), [])
        runs += [each for each in made.get("lint", []) if CHECK in each]

    # The root's is on the whole repository.
    assert checked.pop(".") == [f"cexec modern-app uv run python {CHECK}"]
    # The moves of data are of no app and no library, so it would read no file of theirs.
    assert checked.pop("moves") == []
    for folder, runs in checked.items():
        up = "/".join([".."] * len(Path(folder).parts))
        command = f"cexec modern-app uv run --project {up} python {up}/{CHECK} ."
        assert runs == [command], folder
