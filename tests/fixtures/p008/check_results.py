"""Фиксация наблюдений P008 без подмены ошибок стенда успешным результатом."""

import json

PASSED = "работает"
FAILED = "несовместимо"
NOT_CHECKED = "не проверено"
STATUS = "status"
OBSERVED = "observed"
ERROR = "error"
MISSING = "Нет результата проверки"


def capture(results, name, check):
    try:
        value = check()
        results[name] = {STATUS: PASSED, OBSERVED: value}
    except AssertionError as error:
        results[name] = {STATUS: FAILED, ERROR: str(error)}
    except Exception as error:
        results[name] = {STATUS: NOT_CHECKED, ERROR: str(error)}
    return results[name][STATUS] == PASSED


def write_results(path, results):
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2))


def successful(results):
    return bool(results) and all(row[STATUS] == PASSED for row in results.values())
