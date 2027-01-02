#! /usr/bin/env python
# -*- coding: utf-8 -*-
# Filename:    event_hooks.py
# Description: The plugin's side of the controller's live event stream (UniFi
#              Health 0.15.0), as a mix-in for the Plugin class. It owns one
#              listener (event_stream.EventStream) for each UniFi Controller
#              device, and on the plugin's own thread, a few times between
#              checks, it takes what the listener heard and does everything
#              that touches Indigo: runs the triggers, asks for an early check
#              when a tracked client joins or leaves, writes the four stream
#              states and logs the few lines the stream is allowed. The
#              listener thread itself never calls Indigo. Nothing here imports
#              indigo: devices are reached through the plugin's own methods.
# Author:      CliveS & Claude Fable 5.2; Claude Opus 5.6 (1.1)
# Date:        02-01-2027
# Version:     1.1

from datetime import datetime

import event_stream as es

# The device menu each stream trigger offers (the 0.14.0 pick-a-device menu).
_ANY_UNIFI = ("unifiAP", "unifiSwitch", "unifiGateway")
_WIRED = ("unifiSwitch", "unifiGateway")
STREAM_EVENT_DEVICE_TYPES = {
    es.EV_RESTARTED: _ANY_UNIFI, es.EV_DISCONNECTED: _ANY_UNIFI,
    es.EV_RECONNECTED: _ANY_UNIFI, es.EV_UPGRADED: _ANY_UNIFI,
    es.EV_UPGRADE_FAILED: _ANY_UNIFI, es.EV_ADOPTED: _ANY_UNIFI,
    es.EV_OVERHEAT: _WIRED, es.EV_POE: _WIRED, es.EV_ROGUE_DHCP: _WIRED,
    es.EV_STP: _WIRED,
    es.EV_ROGUE_AP: ("unifiAP",), es.EV_RADAR: ("unifiAP",),
    es.EV_INTERFERENCE: ("unifiAP",),
    es.EV_WAN: ("unifiGateway",),
    es.EV_ROAMED: ("unifiClient",),
    es.EV_THREAT: ("unifiController",), es.EV_ADMIN: ("unifiController",),
    es.EV_UPDATE: ("unifiController",),
}

# The controller states the stream owns. The last three change with every
# event, so SQL Logger is asked to skip them (SQL_LOGGER_CHURN_STATES).
STREAM_STATES = ("eventStreamState", "eventStreamSince", "lastEventText",
                 "eventsToday", "lastEventEpoch")
STREAM_CHURN_STATES = ("lastEventText", "eventsToday", "lastEventEpoch")

TICKS_BETWEEN_POLLS = 4        # looks at the stream in each 2 second wait
EVENT_POLL_GAP      = 15.0     # an event asks for an early check at most this often
EVENT_POLL_TRIES    = 2        # early checks one join or leave may ask for
TEXT_WRITE_GAP      = 5.0      # the text and the count are written at most this often
AHEAD_SECONDS       = 86400    # an event time further ahead than this is not believed
INFO_LINE_GAP       = 600.0    # one Event Log line per kind of event and device in this time
ROGUE_NAMES_SAID    = 5        # differently named rogue networks logged per device in that time
KEYS_COUNTED        = 120

UNPROVEN_STREAM_WORDS = (
    "The controller's live event stream and its triggers are built from other projects' "
    "code and recorded messages, and have not been proven on a real controller yet. If "
    "they work, or do not, please say so on the plugin's GitHub page. Plugins > UniFi "
    "Health > Show Event Stream Status lists what the controller has sent.")


def _truthy(value, default=True):
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return default
    word = str(value).strip().lower()
    if word in ("true", "yes", "on", "1"):
        return True
    if word in ("false", "no", "off", "0"):
        return False
    return default


def _whole(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def wan_filter_wants(props, direction):
    """The WAN trigger's own filter: any change, a port going down (the line
    fails over) or a port coming back (it fails back). An event that does not
    say which way runs only the triggers set to any change."""
    want = str((props or {}).get("direction") or "any").strip().lower()
    return want in ("", "any") or (bool(direction) and want == direction)


def roam_filter_wants(props, same_ap):
    """A move between bands on one access point runs only the roam triggers
    that asked for those too."""
    return (not same_ap) or _truthy((props or {}).get("includeRadio"), False)


def admin_filter_wants(props, from_this_mac):
    """The plugin signs in to the controller itself, so a sign-in from this
    Mac runs only the triggers that asked for those too."""
    return (not from_this_mac) or not _truthy((props or {}).get("ignoreThisMac"), True)


class StreamRecord:
    """What the plugin keeps for one controller's stream."""

    def __init__(self, floor_seconds=0, today="", count=0, last_text=""):
        floor_seconds = max(0, _whole(floor_seconds))
        # Events in the last second seen before a restart count as seen.
        floor_ms = (floor_seconds + 1) * 1000 - 1 if floor_seconds else 0
        self.listener = None
        self.stopped = False         # set once deviceStopComm or shutdown drops it
        self.seen = es.SeenEvents(floor_ms)
        self.quiet = es.QuietLog()
        self.today = today
        self.count = max(0, _whole(count))
        self.last_text = last_text
        self.text_event = None       # a client event whose words are not made yet
        self.last_epoch = floor_seconds
        self.written = {}
        self.last_text_write = 0.0
        self.keys = {}               # event name -> how many, this run
        self.unknown = {}            # event names not known, this run
        self.repeats = 0
        self.watch = {}              # client MAC -> its Indigo device ids
        self.watch_key = None
        self.site = "default"        # the controller device's Site setting
        self.site_key = None
        self.pending = {}            # client MAC -> [what, ap, tries, poll asked at]
        self.last_event_poll = 0.0
        self.info_said = {}


class EventStreamMixin:
    """Mixed in to the Plugin class. Uses the plugin's own controllers,
    client_devices, _reg, _now, _site_of, _hold_left, _fire_event,
    _indigo_ids_for, _indigo_device, _my_addresses, _is_stop and logger."""

    # .. life cycle ...........................................................

    def _events_wanted(self):
        """The Listen for controller events setting; on unless switched off."""
        prefs = getattr(self, "pluginPrefs", None) or {}
        try:
            return _truthy(prefs.get("listenForEvents", True), True)
        except Exception:
            return True

    def _event_stream_start(self, device):
        """A controller device started: make its record. The listener's thread
        begins the first time there is a signed-in session to borrow."""
        records = self._reg("event_streams")
        old = records.pop(device.id, None)
        if old is not None:
            old.stopped = True
        if old is not None and old.listener is not None:
            old.listener.stop()
        states = getattr(device, "states", None) or {}
        try:
            epoch = _whole(states.get("lastEventEpoch"))
            if epoch > self._now() + AHEAD_SECONDS:
                epoch = 0
            today = self._events_today_word()
            same_day = bool(epoch) and datetime.fromtimestamp(epoch).date().isoformat() == today
            record = StreamRecord(floor_seconds=epoch, today=today,
                                  count=states.get("eventsToday") if same_day else 0,
                                  last_text=str(states.get("lastEventText") or ""))
        except Exception:
            record = StreamRecord(today="")
        records[device.id] = record

    def _event_stream_stop(self, controller_id):
        record = self._reg("event_streams").get(controller_id)
        if record is not None:
            record.stopped = True
        self._reg("event_streams").pop(controller_id, None)
        if record is not None and record.listener is not None:
            record.listener.stop()
            record.listener = None

    def _event_stream_stop_all(self):
        """Plugin shutdown: tell every listener to stop, then wait for each."""
        records = self._reg("event_streams")
        for record in list(records.values()):
            record.stopped = True
        listeners = [r.listener for r in list(records.values()) if r.listener is not None]
        for listener in listeners:
            listener._stop.set()
        for listener in listeners:
            listener.stop()
        records.clear()

    def _events_between_polls(self, seconds=2.0):
        """The wait between two looks at the clock in runConcurrentThread,
        with the stream looked at a few times in it. Indigo's stop comes up
        through self.sleep as before."""
        part = float(seconds) / TICKS_BETWEEN_POLLS
        for _ in range(TICKS_BETWEEN_POLLS):
            self._events_tick()
            self.sleep(part)

    def _events_tick(self):
        """One look at every controller's stream. A fault in one is logged
        once and never stops the plugin's checks."""
        for controller_id in list(getattr(self, "controllers", None) or {}):
            try:
                self._events_tick_one(controller_id)
            except Exception as err:
                if self._is_stop(err):
                    raise
                self._events_fault(controller_id, err)

    def _events_fault(self, controller_id, err):
        """One WARNING for each kind of error, then debug lines."""
        said = self._reg("_events_error_said")
        key = type(err).__name__
        if key not in said:
            said[key] = True
            self.logger.warning(
                f"The live event stream could not be handled ({key}: {err}). The "
                f"plugin's normal checks carry on. This is logged once; later ones "
                f"go to the debug log.")
        else:
            self.logger.debug(f"event stream {controller_id}: {key}: {err}")

    # .. one controller, one look ............................................

    def _events_today_word(self):
        return datetime.fromtimestamp(self._now()).date().isoformat()

    def _events_tick_one(self, controller_id):
        record = self._reg("event_streams").get(controller_id)
        cache = self.controllers.get(controller_id)
        if record is None or cache is None:
            return
        now = self._now()
        if not self._events_wanted():
            if record.listener is not None:
                record.listener.stop()
                record.listener = None
            self._events_write_states(controller_id, record, es.STATE_OFF, now, now, force=True)
            return
        if record.listener is None:
            record.listener = es.EventStream(name=str(controller_id))
        listener = record.listener
        listener.set_params(self._events_params(controller_id, cache, record))
        # deviceStopComm may have dropped this record while the listener was
        # being made or started: then nobody else would ever stop it.
        if record.stopped or self._reg("event_streams").get(controller_id) is not record:
            listener.stop()
            record.listener = None
            return
        self._events_refresh_watch(controller_id, cache, record)
        listener.set_watch(record.watch.keys())
        events, hints = listener.drain()
        status = listener.status()
        today = self._events_today_word()
        if today != record.today:
            record.today, record.count = today, 0
        hints = dict(hints)
        for event in events:
            try:
                self._events_handle(controller_id, cache, record, event, hints, now)
            except Exception as err:
                # One event the plugin cannot read must not cost the others.
                if self._is_stop(err):
                    raise
                self._events_fault(controller_id, err)
        self._events_presence(cache, record, hints, now)
        self._events_say(controller_id, record, status, now, bool(cache.get("poll_ok")))
        self._events_write_states(controller_id, record, status["state"], status["since"], now)

    def _events_params(self, controller_id, cache, record):
        """Where the listener should connect, from the session the checks
        already signed in with. None while there is no session, or while
        sign-ins are on hold after a refusal. The Site setting is read from
        Indigo once for each check, not at every look."""
        session = cache.get("session")
        if session is None or self._hold_left(cache):
            return None
        try:
            key = (cache.get("poll_epoch"),)
            if record.site_key != key:
                record.site = self._site_of(self._indigo_device(controller_id))
                record.site_key = key
            return es.stream_params(session, record.site)
        except Exception as err:
            if self._is_stop(err):
                raise
            self._events_fault(controller_id, err)     # said once, not swallowed
            return None

    def _events_refresh_watch(self, controller_id, cache, record):
        """The tracked clients' MACs, read again only when the set of client
        devices changes or a check has finished."""
        clients = getattr(self, "client_devices", None) or {}
        ids = tuple(sorted(d for d, c in list(clients.items()) if c == controller_id))
        key = (ids, cache.get("poll_epoch"))
        if key == record.watch_key:
            return
        watch = {}
        for dev_id in ids:
            try:
                mac = str(self._indigo_device(dev_id).address or "").strip().lower()
            except Exception:
                continue
            if mac:
                watch.setdefault(mac, set()).add(dev_id)
        record.watch, record.watch_key = watch, key

    # .. events ...............................................................

    def _events_names(self, controller_id, cache, event):
        """What to call each device or client an event names: the Indigo
        device's name, else the controller's name for it."""
        names = {}
        macs = {es.event_device_mac(event), es.event_client_mac(event)}
        for field in ("ap_from", "ap_to"):
            macs.add(str(event.get(field) or "").strip().lower())
        for mac in macs:
            if not mac:
                continue
            name = ""
            ids = self._indigo_ids_for(controller_id, mac, registries=(
                "ap_devices", "switch_devices", "gateway_devices", "client_devices"))
            for dev_id in sorted(ids):
                try:
                    name = str(self._indigo_device(dev_id).name or "")
                except Exception:
                    name = ""
                if name:
                    break
            if not name:
                for table in ("devices_by_mac", "clients_by_mac"):
                    row = (cache.get(table) or {}).get(mac)
                    if isinstance(row, dict):
                        name = str(row.get("name") or row.get("hostname") or "")
                    if name:
                        break
            if name:
                names[mac] = name
        return names

    def _events_handle(self, controller_id, cache, record, event, hints, now):
        """One event from the controller: once only, however often it is sent."""
        if not record.seen.is_new(event, int(now * 1000)):
            record.repeats += 1
            return
        key = es.event_key(event)
        kind = es.event_kind(event)
        record.count += 1
        if key in record.keys or len(record.keys) < KEYS_COUNTED:
            record.keys[key] = record.keys.get(key, 0) + 1
        when = es.event_time_ms(event) // 1000
        # A time more than a day ahead is not believed: kept across a restart
        # it would make every later event look old.
        if record.last_epoch < when <= now + AHEAD_SECONDS:
            record.last_epoch = when
        if kind is None:
            if key in record.unknown or len(record.unknown) < KEYS_COUNTED:
                record.unknown[key] = record.unknown.get(key, 0) + 1
            self.logger.debug(f"event stream: an event name not known to the plugin: {key}")
            return
        if kind == es.K_KNOWN:
            return
        client = es.event_client_mac(event)
        if kind in (es.K_CLIENT_ON, es.K_CLIENT_OFF):
            if client:
                hints[client] = ("seen" if kind == es.K_CLIENT_ON else "gone",
                                 es.event_device_mac(event))
            # Joins and leaves come in floods: the names are looked up only
            # when the text is written to the controller device.
            record.text_event = event
            self.logger.debug(f"event stream: {key} for {client or 'a client'}")
            return
        if kind in (es.EV_ROAMED, es.K_ROAM_RADIO):
            same_ap = kind == es.K_ROAM_RADIO
            if client:
                to_ap = str(event.get("ap_to") or "").strip().lower() or es.event_device_mac(event)
                hints[client] = ("seen", to_ap)
            ids = self._indigo_ids_for(controller_id, client, registries=("client_devices",))
            self._fire_event(es.EV_ROAMED, source_id=ids,
                             match=lambda props: roam_filter_wants(props, same_ap))
            record.text_event = event
            self.logger.debug(f"event stream: {key} for {client or 'a client'}")
            return
        if kind == es.EV_ADMIN:
            mine = self._events_from_this_mac(controller_id, event)
            self._fire_event(kind, source_id=controller_id,
                             match=lambda props: admin_filter_wants(props, mine))
            if mine:
                # The plugin's own sign-in: its address and the UniFi admin's
                # name stay out of the controller device's states.
                self.logger.debug("event stream: the plugin's own sign-in")
                return
            record.last_text, record.text_event = es.event_text(event, {}), None
            self.logger.debug(f"event stream: {record.last_text}")
            return
        text = es.event_text(event, self._events_names(controller_id, cache, event))
        record.last_text, record.text_event = text, None
        if kind in es.DEVICE_EVENTS:
            mac = es.event_device_mac(event)
            ids = self._indigo_ids_for(controller_id, mac) if mac else set()
            match = None
            if kind == es.EV_WAN:
                way = es.wan_direction(event)
                match = lambda props: wan_filter_wants(props, way)
            self._fire_event(kind, source_id=ids, match=match)
            if kind == es.EV_ROGUE_AP:
                # By name too: the house's own hidden network must not hide the
                # line about a stranger's in the ten minutes after it.
                since = now - INFO_LINE_GAP
                said = {k for k, when in record.info_said.items()
                        if k[:2] == (kind, mac) and when > since}
                name = (kind, mac, es.network_name(event.get("essid")))
                if name not in said and len(said) >= ROGUE_NAMES_SAID:
                    self.logger.debug(f"event stream: {text}")
                    return
                self._events_info(record, name, text, now, controller_id)
                return
            self._events_info(record, (kind, mac), text, now, controller_id)
            return
        self._fire_event(kind, source_id=controller_id)
        self._events_info(record, (kind, ""), text, now, controller_id)

    def _events_from_this_mac(self, controller_id, event):
        """True when an admin sign-in came from this Mac (the plugin's own)."""
        ip = str(event.get("ip") or "").strip()
        if not ip:
            return False
        try:
            return ip in set(self._my_addresses(self._indigo_device(controller_id)) or ())
        except Exception:
            return False

    def _events_info(self, record, key, text, now, controller_id):
        """One Event Log line for a device or controller event, and no more
        than one for the same kind and device in ten minutes."""
        last = record.info_said.get(key)
        if last is not None and now - last < INFO_LINE_GAP:
            self.logger.debug(f"event stream: {text}")
            return
        if len(record.info_said) > 500:
            record.info_said = {k: when for k, when in record.info_said.items()
                                if now - when < INFO_LINE_GAP}
        record.info_said[key] = now
        try:
            name = str(self._indigo_device(controller_id).name)
        except Exception:
            name = "UniFi Controller"
        self.logger.info(f"{name}: {text}")

    # .. presence .............................................................

    @staticmethod
    def _events_differs(cache, mac, what, ap):
        """True when what the stream says about a client is not what the last
        check found."""
        row = (cache.get("clients_by_mac") or {}).get(mac)
        if what == "gone":
            return row is not None
        if row is None:
            return True
        have = str(row.get("ap_mac") or "").strip().lower() if isinstance(row, dict) else ""
        return bool(ap and have and ap != have)

    def _events_presence(self, cache, record, hints, now):
        """A tracked client the stream says has joined, left or moved, where
        the last check says otherwise, brings the next check forward. The
        check itself then updates the device, by the one path that always
        does, so the stream and the checks can never disagree. One join or
        leave asks for two early checks at most, and all of them together for
        one every fifteen seconds."""
        epoch = cache.get("poll_epoch")
        for mac, hint in hints.items():
            what, ap = hint[0], hint[1]
            have = record.pending.get(mac)
            if have is None or have[0] != what:
                record.pending[mac] = [what, ap, 0, None]
            elif ap:
                have[1] = ap
        # News about a client with no Indigo device, or that the last check
        # already agrees with, is dropped here. Any other entry stays, spent,
        # until the check agrees with it, so the same news heard again cannot
        # ask for more early checks.
        for mac, item in list(record.pending.items()):
            if mac not in record.watch or not self._events_differs(cache, mac, item[0], item[1]):
                del record.pending[mac]
        if not record.pending or not cache.get("poll_ok") or self._hold_left(cache):
            return
        due = [item for item in record.pending.values()
               if item[2] < EVENT_POLL_TRIES and (item[2] == 0 or item[3] != epoch)]
        if not due or now - record.last_event_poll < EVENT_POLL_GAP:
            return
        for item in due:
            item[2] += 1
            item[3] = epoch
        record.last_event_poll = now
        self.next_update = 0.0

    # .. what is logged and written ............................................

    def _events_say(self, controller_id, record, status, now, controller_ok):
        for word in record.quiet.step(status["state"], now, controller_ok):
            try:
                name = str(self._indigo_device(controller_id).name)
            except Exception:
                name = "UniFi Controller"
            if word == "first":
                self.logger.info(f"{name}: listening for the controller's live events.")
                said = self._reg("_unproven_said")
                if not said.get("eventstream"):
                    said["eventstream"] = True
                    self.logger.info(UNPROVEN_STREAM_WORDS)
            elif word == "back":
                self.logger.info(f"{name}: the controller's live event stream is back.")
            elif word == "down":
                how = ("has been down for ten minutes" if status.get("ever_connected")
                       else "could not be opened in ten minutes of trying")
                self.logger.warning(
                    f"{name}: the controller's live event stream {how}. The plugin's normal "
                    f"checks carry on, and it keeps trying to reconnect.")
            elif word == "unsupported":
                reason = status.get("reason")
                if reason == "api key":
                    why = ("the controller does not take an API key for its live event "
                           "stream. The stream needs the controller device to sign in with "
                           "a username and password, with the API key left blank")
                elif reason == "missing":
                    why = "the controller has no live event stream at the address the plugin knows"
                else:
                    why = "the controller refused the live event stream three times in a row"
                self.logger.info(
                    f"{name}: {why}. The plugin's normal checks carry on, and it asks "
                    f"again once an hour.")

    def _events_write_states(self, controller_id, record, state, since, now, force=False):
        """The stream's states, in one write, and only what changed. The state
        and its time go at once; the text and the count wait five seconds
        between writes, so a burst of events is one write."""
        want = {"eventStreamState": state}
        if record.written.get("eventStreamState") != state:
            try:
                want["eventStreamSince"] = datetime.fromtimestamp(since).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError, OverflowError, OSError):
                want["eventStreamSince"] = ""
        if force or now - record.last_text_write >= TEXT_WRITE_GAP:
            if record.text_event is not None:
                event, record.text_event = record.text_event, None
                try:
                    cache = self.controllers.get(controller_id) or {}
                    record.last_text = es.event_text(
                        event, self._events_names(controller_id, cache, event))
                except Exception as err:
                    if self._is_stop(err):
                        raise
                    self._events_fault(controller_id, err)
            want["lastEventText"] = record.last_text
            want["eventsToday"] = record.count
            want["lastEventEpoch"] = record.last_epoch
        batch = [{"key": key, "value": value} for key, value in want.items()
                 if record.written.get(key, object()) != value]
        if not batch:
            return
        device = self._indigo_device(controller_id)
        device.updateStatesOnServer(batch)
        for item in batch:
            record.written[item["key"]] = item["value"]
        if any(item["key"] in STREAM_CHURN_STATES for item in batch):
            record.last_text_write = now

    # .. Plugins > UniFi Health > Show Event Stream Status .....................

    def menu_event_stream_status(self, valuesDict=None, typeId=None):
        """What each controller's stream is doing and what it has sent this
        run, for a support post. Names of events and counts only: nothing an
        event carried is printed."""
        records = self._reg("event_streams")
        if not self._events_wanted():
            self.logger.info("Event stream: Listen for controller events is switched off in "
                             "Plugins > UniFi Health > Configure.")
            return True
        if not records:
            self.logger.info("Event stream: there is no UniFi Controller device running.")
            return True
        for controller_id, record in list(records.items()):
            try:
                name = str(self._indigo_device(controller_id).name)
            except Exception:
                name = f"Controller {controller_id}"
            status = record.listener.status() if record.listener is not None else {
                "state": es.STATE_OFF, "since": self._now(), "connects": 0, "types": {},
                "dropped": 0, "failures": 0, "last_failure": ""}
            try:
                since = datetime.fromtimestamp(status["since"]).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError, OverflowError, OSError):
                since = "an unknown time"
            self.logger.info(
                f"{name}: the event stream is {status['state']} since {since}. It has "
                f"connected {status.get('connects', 0)} time(s) this run, and "
                f"{status.get('failures', 0)} attempt(s) or connection(s) ended"
                + (f" (the last: {status['last_failure']})" if status.get("last_failure") else "")
                + ".")
            self.logger.info(
                f"    Events handled today: {record.count}. Repeats ignored this run: "
                f"{record.repeats}. Events lost to a full queue: {status.get('dropped', 0)}.")
            types = sorted((status.get("types") or {}).items(), key=lambda t: (-t[1], t[0]))
            if types:
                self.logger.info("    Messages by kind: "
                                 + ", ".join(f"{kind} {n}" for kind, n in types[:30]) + ".")
            else:
                self.logger.info("    No message has arrived yet.")
            keys = sorted(record.keys.items(), key=lambda t: (-t[1], t[0]))
            if keys:
                self.logger.info("    Events by name: "
                                 + ", ".join(f"{key} {n}" for key, n in keys[:40]) + ".")
            if record.unknown:
                unknown = sorted(record.unknown.items(), key=lambda t: (-t[1], t[0]))
                self.logger.info(
                    "    Event names the plugin does not know yet (worth reporting on "
                    "GitHub): " + ", ".join(f"{key} {n}" for key, n in unknown[:40]) + ".")
        return True
