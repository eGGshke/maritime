from bridge.visualization import NULLABLE_FIELD, NULL_TYPE, TYPE_FIELD


def display_schema(schema):
    """Копия схемы для визуализации; исходный контракт и JSON сообщения не изменяются."""
    if isinstance(schema, dict):
        result = {key: display_schema(value) for key, value in schema.items()}
        types = result.get(TYPE_FIELD)
        if isinstance(types, (list, tuple)) and len(types) == 2 and types.count(NULL_TYPE) == 1:
            # Lichtblick требует один конкретный тип. null остаётся в сообщениях.
            result[TYPE_FIELD] = next(kind for kind in types if kind != NULL_TYPE)
            result[NULLABLE_FIELD] = True
        return result
    if isinstance(schema, list):
        return [display_schema(value) for value in schema]
    if isinstance(schema, tuple):
        return tuple(display_schema(value) for value in schema)
    return schema
