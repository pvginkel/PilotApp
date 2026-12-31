"""The words of the tools on the dashboard's data."""

from tests.words.analytics.found_work import FOUND_WORK
from tests.words.analytics.master_data import MASTER_DATA
from tests.words.analytics.views import VIEWS
from tests.words.analytics.work_digest import WORK_DIGEST
from tests.words.analytics.workflow_views import WORKFLOW_VIEWS

ANALYTICS = {**FOUND_WORK, **WORK_DIGEST, **VIEWS, **MASTER_DATA, **WORKFLOW_VIEWS}
