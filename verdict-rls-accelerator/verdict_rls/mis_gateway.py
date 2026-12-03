from typing import Annotated, Literal

from pydantic import Field

from .integrations import JsonSystem, MisJsonRequest
from .models import Input, Key

Pointer = Annotated[str, Field(pattern=r"^(?:/(?:[^~/]|~[01])*)+$", max_length=400)]
CollectionName = Literal["diagnoses", "medications", "observations"]
MISSING = object()


class CollectionMapping(Input):
    path: Pointer
    fields: dict[Key, Pointer] = Field(min_length=1, max_length=40)


class GatewayMapping(Input):
    source_system: JsonSystem = "generic"
    fields: dict[Key, Pointer] = Field(default_factory=dict, max_length=40)
    collections: dict[CollectionName, CollectionMapping] = Field(default_factory=dict)


def from_pointer(value, pointer):
    for token in pointer[1:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, dict) or key not in value:
            return MISSING
        value = value[key]
    return value


def mapped_fields(row, fields):
    result = {}
    for key, path in fields.items():
        value = from_pointer(row, path)
        if value is not MISSING:
            result[key] = value
    return result


def map_export(export, mapping):
    if not isinstance(export, dict):
        raise ValueError("Выгрузка МИС должна быть объектом JSON")
    patient = mapped_fields(export, mapping.fields)
    for name, collection in mapping.collections.items():
        section = from_pointer(export, collection.path)
        if name in patient:
            raise ValueError(f"{name} задан одновременно в fields и collections")
        if section is MISSING:
            continue
        if not isinstance(section, list) or not all(isinstance(row, dict) for row in section):
            raise ValueError(f"{name} должен содержать список объектов")
        patient[name] = [mapped_fields(row, collection.fields) for row in section]
        if any(not row for row in patient[name]):
            raise ValueError(f"В разделе {name} есть строка без сопоставленных полей")
    if not patient:
        raise ValueError("По карте не найдено ни одного поля случая")
    for section, flag in (("diagnoses", "diagnoses_complete"), ("medications", "medication_list_complete")):
        if patient.get(flag) and patient.get(section) is None:
            raise ValueError(f"Подтверждена полнота {section}, но сам список отсутствует")
    return MisJsonRequest(source_system=mapping.source_system, patient=patient)
