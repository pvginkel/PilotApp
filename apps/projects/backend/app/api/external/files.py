"""The projects' files, for a service: a folder's entries, the files that a pattern
matches, and one file's text."""

from typing import Any

from dependency_injector.wiring import Provide, inject
from flask import Blueprint
from pilot_projects_client.files import (
    EntrySchema,
    FileQuerySchema,
    FilesQuerySchema,
    FilesSchema,
    FileTextSchema,
    FolderQuerySchema,
    FolderSchema,
)
from spectree import Response as SpectreeResponse

from app.schemas.common import ApiErrorResponseSchema
from app.services.container import ServiceContainer
from app.services.tree_read_service import TreeReadService
from app.utils.spectree_config import external_api

files_bp = Blueprint("files", __name__)


@files_bp.route("/files", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=FolderSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def list_files(
    query: FolderQuerySchema,
    tree_read_service: TreeReadService = Provide[ServiceContainer.tree_read_service],
) -> Any:
    """List what is in a folder of the projects' files. Without a path that is their
    root, where every project has its folder, an archived one too.

    The list is whole, and the same for every caller. A file's path is refused with a
    `409`.
    """
    return FolderSchema(
        entries=[
            EntrySchema(path=entry.path, is_folder=entry.is_directory)
            for entry in tree_read_service.entries(query.path)
        ]
    )


@files_bp.route("/files/matches", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=FilesSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def find_files(
    query: FilesQuerySchema,
    tree_read_service: TreeReadService = Provide[ServiceContainer.tree_read_service],
) -> Any:
    """Find the files whose path matches a pattern, among those of every project.

    The list is whole, and the same for every caller.
    """
    return FilesSchema(paths=tree_read_service.matches(query.pattern))


@files_bp.route("/files/text", methods=["GET"])
@external_api.validate(
    resp=SpectreeResponse(
        HTTP_200=FileTextSchema,
        HTTP_400=ApiErrorResponseSchema,
        HTTP_401=ApiErrorResponseSchema,
        HTTP_403=ApiErrorResponseSchema,
        HTTP_404=ApiErrorResponseSchema,
        HTTP_409=ApiErrorResponseSchema,
        HTTP_503=ApiErrorResponseSchema,
    )
)
@inject
def read_file(
    query: FileQuerySchema,
    tree_read_service: TreeReadService = Provide[ServiceContainer.tree_read_service],
) -> Any:
    """Read the text of a file, by its path or by a link: the whole of it, the lines of a
    range, or the last ones.

    The answer is the same for every caller. What is no file, a file that is no text, and
    a whole file of more than 128 KB are refused with a `409`.
    """
    text = tree_read_service.text(
        query.path, query.start_line, query.end_line, query.tail_lines
    )
    return FileTextSchema(
        lines=list(text.lines),
        first_line=text.first,
        total_lines=text.total_count,
        sha256=text.sha256,
        cut=text.limit_hit,
        line_cut=text.line_cut,
    )
