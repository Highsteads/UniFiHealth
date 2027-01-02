---
title: Live events
nav_order: 5.5
---

# Live events

The plugin normally asks the controller how things are once a minute. A UniFi controller also offers a **live event stream**: one connection that stays open, down which the controller says what happens as it happens: an access point restarted, a phone roamed, radar was detected. The plugin can listen to it, and each kind of event has its own trigger.

Everything on this page is **Built from the documents, not yet proven**, unless it says otherwise. The plugin was written from what other open projects read from the same stream and from the messages they recorded, and most of it has not yet been seen working against a real controller. The first time the stream connects, the Event Log says so and asks for a report. If something here does not match what your controller does, please say so on the Indigo forum or in a GitHub issue. **Show Event Stream Status**, below, gives you the facts to send.

## What it does and does not do

- **It only listens.** Nothing is sent to the controller down this connection apart from what opens it and holds it open. It works with **Never change the network** ticked.
- **The regular checks carry on.** The stream adds speed, it replaces nothing. If the controller will not offer the stream, or it drops, every device and every older trigger works as before.
- **It never signs in by itself.** It borrows the sign-in the regular checks already hold, so it cannot add to the sign-in attempts that make a UniFi console lock an account out.
- **Presence gets faster.** When the stream says a device you follow has joined, left or roamed, the plugin runs its regular check straight away instead of waiting for the next one. The check still decides whether the device is home, so the stream and the check can never disagree. Leaving still waits the **Presence: away after** time, as before.

## Switching it on and off

It is on to start with. **Plugins → UniFi Health → Configure → Listen for controller events** switches it off and on, and takes effect within a second or two of **Save**, with no restart.

The stream uses the **Site** set on the controller device.

## The controller device's states

| Shown as | State | What it means |
|---|---|---|
| **Event Stream State** | `eventStreamState` | **connecting** before the first connection, **connected**, **reconnecting** after a drop, **off** when the setting is unticked, or **not supported** when the controller refuses the stream. |
| **Event Stream State Since** | `eventStreamSince` | When it changed to that, as a date and time. |
| **Last Controller Event** | `lastEventText` | The newest event in plain words, such as "Garage Switch restarted." An administrator's sign-in is shown without the user name, and the plugin's own sign-ins are left out. |
| **Controller Events Today** | `eventsToday` | How many events have arrived since midnight. |

`lastEventText`, `eventsToday` and a fifth state the plugin uses for bookkeeping, `lastEventEpoch`, change often, so they are kept out of SQL Logger's history in the way [How it works](how-it-works.md) describes. `eventStreamState` is kept, so you can see when the stream dropped.

## The triggers

To use one, create a trigger, set its type to **UniFi Health**, and choose one of the events whose name starts **Live Event:**. Each can be set to one device, or left on **any**. Each runs once for each event the controller sends. If the controller sends the same event again after a reconnect, or the plugin restarts, it does not run again.

| Trigger | When it runs | Devices you can pick | Status |
|---|---|---|---|
| **A UniFi Device Restarted** | The controller reports that an access point, switch or gateway restarted. | Access points, switches, gateways | Built from the documents, not yet proven |
| **A UniFi Device Lost Contact With the Controller** | The controller stops hearing from one. | Access points, switches, gateways | Built from the documents, not yet proven |
| **A UniFi Device Connected to the Controller Again** | The controller hears from it again. | Access points, switches, gateways | Built from the documents, not yet proven |
| **A UniFi Device's Firmware Was Updated** | A firmware update finished. | Access points, switches, gateways | Built from the documents, not yet proven |
| **A Firmware Update Failed** | A firmware update did not finish. | Access points, switches, gateways | Built from the documents, not yet proven |
| **A UniFi Device Was Adopted** | The controller adopted a device, or adopted it again by itself. | Access points, switches, gateways | Built from the documents, not yet proven |
| **A Switch Is Overheating** | A switch reports that it is too hot. | Switches, gateways | Built from the documents, not yet proven |
| **A PoE Overload or a PoE Port Lost Power** | A switch reports that its ports asked for more PoE power than it can give, or that it cut power to a port. | Switches, gateways | Built from the documents, not yet proven |
| **A Rogue Access Point Was Detected** | An access point hears a network that the controller does not count as yours. It is often harmless: see the note below. | Access points | The report has been seen from a UniFi Dream Router 7, the trigger itself is not yet proven |
| **A Rogue DHCP Server Was Detected** | A switch sees a second device handing out addresses. | Switches, gateways | Built from the documents, not yet proven |
| **Radar Was Detected (DFS channel change)** | An access point on a 5 GHz channel shared with radar heard radar, and has to change channel. | Access points | Built from the documents, not yet proven |
| **Possible Interference Was Reported** | An access point reports interference on its channel. | Access points | Built from the documents, not yet proven |
| **A Port Was Blocked to Stop a Network Loop (STP)** | A switch closed a port because it found a loop in the cabling. | Switches, gateways | Built from the documents, not yet proven |
| **An Internet Port Failed Over or Came Back** | A gateway's internet port stopped working or started again. **Run when** can be **A port changes either way**, **A port stops working (failover)** or **A port works again (failback)**. An event that does not say which way the port went runs only a trigger set to either way. | Gateways | Built from the documents, not yet proven |
| **A Client Roamed to Another Access Point** | A Wi-Fi device you follow moved from one access point to another. Tick **Band changes too** to run it as well when the device only changes band on the same access point. | UniFi WiFi Client devices | Built from the documents, not yet proven |
| **The Gateway Raised a Threat Alert (IPS)** | The gateway's intrusion prevention raised an alert. An attack or a scan can raise many alerts in a row, and each runs the trigger, so a Pushover or email sent from it wants a limit of its own. | Controllers | Built from the documents, not yet proven |
| **An Administrator Signed In to the Controller** | Someone signed in to the controller. **Ignore this Mac** is ticked to start with, so the plugin's own sign-ins do not run it. One project that reads this stream says the controller does not send this event at all, so it may never run. | Controllers | Built from the documents, not yet proven |
| **A Controller Update Is Available** | The controller says a new version of itself is ready. | Controllers | Built from the documents, not yet proven |

Two things to know about the device you pick:

- A trigger set to one device runs only when that device has an Indigo device. A switch with no Indigo device still runs a trigger left on **any**.
- A console that is both your router and an access point, such as a Dream Router, has two Indigo devices. An event about it runs a trigger set to either.

A **rogue access point** is the controller's own word, and it does not mean that anybody has got into your network. On the Dream Router 7 where it was seen, the two access points reported were the house's own. They were sending out a hidden network, with a name that starts `element-`, which UniFi makes itself. The Event Log and **Last Controller Event** give the network's name when the controller sends one, so you can see whether you know it.

The older triggers on the [Actions and triggers](actions-and-triggers.md) page, such as **An Access Point Rebooted** and **The Internet Line Was Lost**, are worked out from the regular checks and are unchanged. They are the ones to rely on until the live events are proven.

Joining and leaving have no live trigger of their own. Use **A Tracked Client Arrived** and **A Tracked Client Left**. The stream makes arriving quicker. Leaving still waits the **Presence: away after** time, so it is no quicker than before.

## What the Event Log says

The stream is kept quiet on purpose:

- One line the first time it connects, and one line saying it is not yet proven.
- Nothing when it drops and reconnects, which a controller does now and then.
- One warning when it has been down for ten minutes while the controller itself is still answering, and one line when it comes back.
- One line if the controller will not offer the stream, with the reason. The plugin then asks again once an hour.
- One line for each event about your UniFi devices or your internet line, in plain words, and at most one every ten minutes for the same kind of event on the same device. A rogue access point is counted by its network's name as well, so a name you have not seen still gets its line, up to five names from one device in ten minutes. Clients joining, leaving and roaming, and sign-ins, are written only at the **Debug** log level.

An event the plugin does not know is counted and otherwise ignored.

## Show Event Stream Status

**Plugins → UniFi Health → Show Event Stream Status** writes to the Event Log, for each controller: whether the stream is connected and since when, how many events were handled today, how many messages of each kind the controller has sent, how often each event name has arrived, and the names the plugin does not know yet. Apart from the name you gave the controller device in Indigo, it holds only event names and counts: no addresses, no device or client names and no sign-in details. If you are reporting how the stream behaves on your controller, this is what to send.

## When the stream is "not supported"

- **The controller does not take an API key for the stream.** No project the plugin was built from sends an API key to this connection, so whether a controller accepts one is not known. If yours refuses it, the stream needs the controller device to sign in with a username and password, with the API key left blank.
- **The controller has no stream at the address the plugin knows.** The plugin tries the address used by UniFi OS consoles, or the one used by the older UniFi Network application, whichever your controller is.
- **The controller refused it three times in a row.** The plugin stops asking for an hour, so that refusals cannot pile up.

In each case the regular checks carry on and nothing else changes.

## Where this came from

The table of event names and the way the plugin sends its keep-alive frames are adapted from [durosity's Indigo-Unifi](https://github.com/durosity/Indigo-Unifi). The recorded messages in the tests are from [aiounifi](https://github.com/Kane610/aiounifi). The names of the fields inside each event were checked against [ioBroker.unifi-network](https://github.com/Scrounger/ioBroker.unifi-network), and the newer notices against [node-unifi](https://github.com/jens-maus/node-unifi). All four are MIT-licensed. With thanks to their authors.
