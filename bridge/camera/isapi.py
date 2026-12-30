from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from math import ceil, floor
from xml.etree import ElementTree as ET

from . import (
    ABSOLUTE, ABSOLUTE_HIGH, AUTH_HTTP_CODES, AUTH_XML_CODES, AXES, AZIMUTH, CAPABILITIES, CAP_ROOTS, CONTINUOUS,
    ELEVATION, EMPTY, GET, HTML_PREFIXES, HTML_TAG, PTZ_HTTP_TIMEOUT_S, MAX, MAX_TAG, MIN, MIN_TAG, MODEL_RANGES,
    NOT_CONTINUOUS, NOT_MOMENTARY, OK_CODE, OK_STRING, PAN, MOMENTARY, MOMENTARY_TAG, DURATION,
    ISAPI_SPEED_LIMIT, MAX_PULSE_MS,
    PTZ_DATA, PTZ_STATUS, PUT, RANGE_PATHS, SPEED_ZOOM, STATUS, STATUS_CODE, STATUS_STRING, SUB_STATUS, TILT,
    TRANSIENT_HTTP_CODES,
    TRUE, XML_ENCODING, XML_HEADERS, XML_MAX_BYTES, XML_NAMESPACE, XML_NAMESPACE_END, XML_NAMESPACE_KEY, XML_VERSION,
    XML_VERSION_KEY, ZOOM,
)


class CameraError(Exception):
    pass


class TransportError(CameraError):
    pass


class AuthorizationError(CameraError):
    pass


class RejectedError(CameraError):
    pass


@dataclass(frozen=True)
class Position:
    azimuth: int
    elevation: int
    zoom: int

    def values(self):
        return self.azimuth, self.elevation, self.zoom


@dataclass(frozen=True)
class Capabilities:
    ranges: tuple
    stop_supported: bool
    momentary_supported: bool = True

    def contains(self, position):
        return all(low <= value <= high for value, (low, high) in zip(position.values(), self.ranges))


def local_name(tag):
    return tag.rpartition(XML_NAMESPACE_END)[-1]


def child(parent, name):
    return next((element for element in parent if local_name(element.tag) == name), None) if parent is not None else None


def value(parent, name):
    element = child(parent, name)
    return (element.text or EMPTY).strip() if element is not None else EMPTY


def parse_xml(data):
    if len(data) > XML_MAX_BYTES:
        raise CameraError()
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        raise CameraError() from None


def parse_status(data):
    root = parse_xml(data)
    high = child(root, ABSOLUTE_HIGH)
    if local_name(root.tag) != PTZ_STATUS or high is None:
        raise CameraError()
    try:
        return Position(*(int(value(high, axis)) for axis in AXES))
    except ValueError:
        raise CameraError() from None


def read_range(element):
    if element is None:
        raise CameraError()
    try:
        low = Decimal(element.get(MIN, value(element, MIN_TAG)))
        high = Decimal(element.get(MAX, value(element, MAX_TAG)))
    except (InvalidOperation, ValueError):
        raise CameraError() from None
    if not (low.is_finite() and high.is_finite() and low < high):
        raise CameraError()
    return low, high


def parse_capabilities(data):
    root = parse_xml(data)
    if local_name(root.tag) not in CAP_ROOTS:
        raise CameraError()
    high = child(root, ABSOLUTE_HIGH)
    ranges = []
    for axis, (space, name), (model_low, model_high) in zip(AXES, RANGE_PATHS, MODEL_RANGES):
        direct = child(high, axis)
        if direct is None:
            direct = child(root, axis)
        if direct is not None:
            low, upper = read_range(direct)
        else:
            low, upper = read_range(child(child(root, space), name))
            # У нормированного пространства 0..1 нет масштаба AbsoluteHigh.
            # Для проверенной DS-I205M(C) применяем подтверждённые механические пределы.
            if low == 0 and upper == 1:
                low, upper = model_low, model_high
        low, upper = max(model_low, ceil(low)), min(model_high, floor(upper))
        if low >= upper:
            raise CameraError()
        ranges.append((low, upper))
    return Capabilities(tuple(ranges), value(root, NOT_CONTINUOUS).lower() != TRUE,
                        value(root, NOT_MOMENTARY).lower() != TRUE)


def xml_data(fields, absolute=False, duration=None):
    root = ET.Element(PTZ_DATA, {XML_VERSION_KEY: XML_VERSION, XML_NAMESPACE_KEY: XML_NAMESPACE})
    parent = ET.SubElement(root, ABSOLUTE_HIGH) if absolute else root
    for name, number in fields:
        ET.SubElement(parent, name).text = str(number)
    if duration is not None:
        ET.SubElement(ET.SubElement(root, MOMENTARY_TAG), DURATION).text = str(duration)
    return ET.tostring(root, encoding=XML_ENCODING, xml_declaration=True)


def confirm_response(data):
    root = parse_xml(data)
    status = value(root, STATUS_CODE)
    message = value(root, STATUS_STRING).lower()
    if value(root, SUB_STATUS).lower() in AUTH_XML_CODES:
        raise AuthorizationError()
    if not status:
        raise CameraError()
    if status != OK_CODE or (message and message != OK_STRING):
        raise RejectedError()


class ISAPIClient:
    def __init__(self, config, gate, session=None, timeout=PTZ_HTTP_TIMEOUT_S):
        if session is None:
            import requests
            from requests.auth import HTTPDigestAuth
            session = requests.Session()
            session.trust_env = False
            session.auth = HTTPDigestAuth(config.user, config.password)
        self.config, self.gate, self.session = config, gate, session
        self.timeout = timeout

    def _request(self, method, endpoint, data=None):
        if self.gate.blocked.is_set():
            raise AuthorizationError()
        try:
            with self.session.request(method, self.config.http_url(endpoint), data=data, headers=XML_HEADERS,
                                      timeout=self.timeout, allow_redirects=False, stream=True) as response:
                if response.status_code in AUTH_HTTP_CODES or 300 <= response.status_code < 400:
                    raise AuthorizationError()
                if response.status_code in TRANSIENT_HTTP_CODES or 500 <= response.status_code < 600:
                    raise TransportError()
                if 400 <= response.status_code < 500:
                    raise RejectedError()
                if not 200 <= response.status_code < 300:
                    raise CameraError()
                body = response.raw.read(XML_MAX_BYTES + 1, decode_content=True)
            if len(body) > XML_MAX_BYTES:
                raise CameraError()
            if body.lstrip().lower().startswith(HTML_PREFIXES):
                raise AuthorizationError()
            root = parse_xml(body)
            if local_name(root.tag).lower() == HTML_TAG or value(root, SUB_STATUS).lower() in AUTH_XML_CODES:
                raise AuthorizationError()
            if method == PUT:
                confirm_response(body)
            return body
        except AuthorizationError:
            self.gate.deny()
            raise
        except CameraError:
            raise
        except OSError:
            # Исключения транспорта и URL не передаются в логи или ROS2.
            raise TransportError() from None
        except Exception as error:
            try:
                from urllib3.exceptions import HTTPError
            except ImportError:
                raise CameraError() from None
            if isinstance(error, HTTPError):
                raise TransportError() from None
            raise CameraError() from None

    def capabilities(self):
        return parse_capabilities(self._request(GET, CAPABILITIES))

    def status(self):
        return parse_status(self._request(GET, STATUS))

    def move(self, position):
        fields = ((ELEVATION, position.elevation), (AZIMUTH, position.azimuth), (ZOOM, position.zoom))
        self._request(PUT, ABSOLUTE, xml_data(fields, absolute=True))

    def stop(self):
        self._request(PUT, CONTINUOUS, xml_data(((PAN, 0), (TILT, 0), (SPEED_ZOOM, 0))))

    def momentary(self, pan, tilt, duration):
        if (any(type(speed) is not int or abs(speed) > ISAPI_SPEED_LIMIT for speed in (pan, tilt))
                or type(duration) is not int or not 1 <= duration <= MAX_PULSE_MS or not (pan or tilt)):
            raise ValueError()
        fields = ((PAN, pan), (TILT, tilt), (SPEED_ZOOM, 0))
        self._request(PUT, MOMENTARY, xml_data(fields, duration=duration))

    def close(self):
        self.session.close()
