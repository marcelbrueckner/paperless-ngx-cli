"""Method for editing documents."""

from typing import Annotated, Any, List, Literal, Optional

from cyclopts import Group, Parameter
from pypaperless.models import DocumentCustomFieldList

from pypaperless_cli.api import PaperlessAsyncAPI
from pypaperless_cli.utils import converters, groups, validators
from pypaperless_cli.utils.types import CustomFieldKeyValue, Document

group_tags = Group(name = "Tags parameters", sort_key=groups.standard_fields.sort_key+1)
group_custom_fields = Group(name = "Custom fields parameters", sort_key=group_tags.sort_key+1)

def _none_if_empty(value: Any) -> Any:
    """An empty value clears a field, Paperless-ngx expects `null` for that."""
    return None if value == "" else value

async def edit(
    id: Document,
    /, *,
    asn: Optional[int | Literal[""]] = None,
    correspondent: Optional[int | Literal[""]] = None,
    document_type: Optional[int | Literal[""]] = None,
    storage_path: Optional[int | Literal[""]] = None,
    title: Optional[str] = None,
    created_date: Optional[str] = None,
    
    # Handle tags
    add_tags: Annotated[
        Optional[List[str|int]],
        Parameter(
            name = ["--tags", "--add-tags"],
            negative = [],
            group = group_tags,
            # Assigning converter/validator to custom type doesn't work with the current version of Cyclopts,
            # thus explicitly adding it to parameter
            converter = converters.tag_name_to_id,
            validator = validators.tag_exists
        )] = None,
    remove_tags: Annotated[
        Optional[List[str|int]],
        Parameter(
            negative = [],
            group = group_tags,
            # Assigning converter/validator to custom type doesn't work with the current version of Cyclopts,
            # thus explicitly adding it to parameter
            converter = converters.tag_name_to_id,
            validator = validators.tag_exists
        )] = None,

    add_custom_fields: Annotated[
        Optional[List[CustomFieldKeyValue]],
        Parameter(
            name = ["--custom-fields", "--add-custom-fields"],
            negative = [],
            group = group_custom_fields,
            # Assigning converter/validator to custom type doesn't work with the current version of Cyclopts,
            # thus explicitly adding it to parameter
            converter = converters.custom_field_name_to_id,
            validator = validators.custom_field_exists
        )] = None,
    remove_custom_fields: Annotated[
        Optional[List[CustomFieldKeyValue]],
        Parameter(
            negative = [],
            group = group_custom_fields,
            # Assigning converter/validator to custom type doesn't work with the current version of Cyclopts,
            # thus explicitly adding it to parameter
            converter = converters.custom_field_name_to_id,
            validator = validators.custom_field_exists
        )] = None
    ) -> None:

    """Update a document's information.
    
    Parameters
    ----------
    id: int
        The ID of the document to be updated.
    asn: int
        Archive serial number. The unique identifier of the document in your physical document binders.
        An empty value clears it.
    correspondent: int
        ID of the correspondent. An empty value clears it.
    document_type: int
        ID of the document type. An empty value clears it.
    storage_path: int
        ID of the storage path. An empty value clears it.
    title: str
        Document title. An empty value clears it.
    created_date: str
        The ISO 8601 date (YYYY-MM-DD) the document was initially issued.

    add_tags: List[str|int]
        Assign tags. Requires the ID or the exact name of the tags.
    remove_tags: List[str|int]
        Unassign tags. Requires the ID or the exact name of the tags.

    add_custom_fields: List[CustomFieldKeyValue]
        Assign custom fields (--custom-fields <NAME|ID>), optionally set a value (--custom-fields <NAME|ID>=VALUE).
        To clear a custom field, set VALUE to an empty string.
    remove_custom_fields: List[CustomFieldKeyValue]
        Unassign given custom fields.
    """

    # Paperless-ngx requires a created date
    if created_date == "":
        raise ValueError("The created date can't be cleared")

    async with PaperlessAsyncAPI() as paperless:
        # Populate custom fields cache so document custom field values are typed
        paperless.runtime.cache.custom_fields = await paperless.custom_fields.as_dict()

        # Define how document should be updated
        only_changed: bool = True
        document = await paperless.documents(id)
        if document.custom_fields is None:
            document.custom_fields = DocumentCustomFieldList()

        if asn is not None:
            document.archive_serial_number = _none_if_empty(asn)

        if correspondent is not None:
            document.correspondent = _none_if_empty(correspondent)

        if document_type is not None:
            document.document_type = _none_if_empty(document_type)

        if storage_path is not None:
            document.storage_path = _none_if_empty(storage_path)

        # Paperless-ngx expects an empty string instead of `null` to clear the title
        if title is not None:
            document.title = title
        
        if created_date:
            from datetime import datetime
            document.created = datetime.strptime(created_date, "%Y-%m-%d").date()

        if remove_tags:
            # Only keep tags not in `remove_tags``
            document.tags = [t for t in document.tags if t not in remove_tags]

        if add_tags:
            # Union existing and new tags, removing duplicate entries
            document.tags = list(dict.fromkeys(document.tags + add_tags))

        if remove_custom_fields:
            # Remove given custom field if it's assigned to document
            for f in remove_custom_fields:
                if f["id"] in document.custom_fields:
                    document.custom_fields.remove(f["id"])

            # Custom fields are only updated by paperless-api when updating all fields (PUT)
            only_changed = False

        if add_custom_fields:
            for f in add_custom_fields:
                value = _none_if_empty(f["value"])

                if f["id"] in document.custom_fields:
                    # Update existing custom fields with possibly new values
                    # (re-drafted instead of assigning `.value`, which pydantic wouldn't validate)
                    if f["value"] is not None:
                        custom_field = await paperless.custom_fields(f["id"])
                        document.custom_fields.remove(f["id"])
                        document.custom_fields.add(custom_field.draft_value(value))
                else:
                    # Add new custom fields
                    custom_field = await paperless.custom_fields(f["id"])
                    document.custom_fields.add(custom_field.draft_value(value))
            
            # Custom fields are only updated by paperless-api when updating all fields (PUT)
            only_changed = False

        try:
            await paperless.documents.update(document, only_changed=only_changed)
        except Exception as e:
            raise ValueError(str(e))
