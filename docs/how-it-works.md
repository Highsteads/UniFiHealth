---
title: How it works
nav_order: 4
---

# How it works

You do not need to know all of this to use the plugin. It is here for anyone who wants to know what is going on, and for setting up the geofence, which needs a few steps outside Indigo.

## Checking the controller

Every 60 seconds, or whatever you set in **Update frequency**, the plugin asks the controller for its list of devices, the devices connected to it, its own health report and the neighbouring networks its access points can hear. It brings the controller, access point and UniFi WiFi Client devices up to date from those answers.

It gives up after eight seconds if it cannot reach the controller at all.

An answer only counts when it is a proper one. If the controller answers with an error inside it, or with no list where a list should be, the check counts as one with no answer. It is never read as a network with no devices, so it cannot make devices look gone or get them deleted.

A controller device saved without its address or sign-in details shows **Not configured** and is left alone, with one line in the Event Log saying what it needs. It is not an outage, so no trigger or Pushover message comes of it.

A UniFi OS console reached on a port other than 443 works, and a mistyped port or address is caught when you save the controller device.

If the controller cannot be found, the controller device shows **Unreachable** and the Event Log has a warning at each check until it can. If the controller turns the username and password away, the device shows **Sign-in refused**. So does an older controller that answers a wrong password with its own error, and an account that wants two-step verification, which the plugin cannot give. The plugin waits before it asks again: 5 minutes, then 10, 20, 40, and at most 60. A console locks an account after several wrong sign-ins, and asking every minute would keep that lock going. Nothing else signs in during that wait either: the actions, the minimum RSSI menu items and **Test Connection** send nothing and say why in the Event Log. Once the plugin is signed in, it waits up to 45 seconds for each answer, since a UDR7 sometimes takes 10 to 30 seconds to list its devices. A single check that gets no answer says nothing and the plugin tries again at the next check. A second in a row gives one warning in the Event Log. If three checks in a row get no answer, the controller device shows **Unreachable**, just as it does when the plugin cannot sign in. While the controller is not answering, the access point and UniFi WiFi Client devices keep what they last showed, with one exception: a phone with a geofence switch paired follows the switch, as the next section explains. When the controller answers again after that warning, or after it has shown **Unreachable**, the log says how many checks were missed and roughly how long it was gone.

The plugin only reads from the controller, apart from the things you ask for yourself: restarting an access point, flashing its light, setting an access point's transmit power, power-cycling a PoE port (with **Power Cycle PoE Port** or **Power Cycle This Port (PoE)**), blocking, unblocking or reconnecting a client, and the **Apply Minimum RSSI** menu item. While the controller is refusing sign-ins, none of them is sent, because each refused sign-in keeps the controller's lock going. The actions are not sent while the controller is not answering its checks either.

Each has a limit, so a trigger that fires over and over cannot keep hitting the same thing. An access point is restarted at most once in ten minutes. A band's transmit power on one access point is changed at most once in five minutes. Each client command is sent at most once a minute for a device. A PoE port is asked at most once in five minutes and four times a day. The PoE and client limits are kept in a small file in Indigo's Preferences folder, so restarting the plugin does not start them again.

When the controller's reply to a command or a setting is lost on the way back, the plugin cannot know whether it acted. The Event Log says it **may have**, and the plugin reads back what happened at the next check, or straight away for a setting. It never sends the command again blind, because sending a restart or a power cycle twice is worse than not knowing for a minute.

## Listening between checks

Between checks the plugin also listens to the controller's live event stream, if the controller offers one and **Listen for controller events** is ticked. It is a single connection that stays open, on a thread of its own, and it uses the sign-in the checks already hold: it never signs in by itself. Twice a second the plugin looks at what has arrived. An event runs its trigger once, however often the controller sends it. News that a device you follow has joined, left or roamed brings the next check forward, at most once in 15 seconds and twice for one piece of news, and the check then updates the device in the usual way, so presence has one source of truth. If the stream drops the plugin reconnects, waiting 5 seconds at first and doubling up to 5 minutes, and the checks carry on throughout. Built from the documents, not yet proven. [Live events](event-stream.md) has the detail.

## Keeping the list of access points in step

After each check, the plugin creates a device for any access point that does not have one yet, and files it in the **UniFi Health** folder. Each time the plugin starts it also moves all of its devices into that folder, creating the folder if it has gone.

When you remove an access point or a switch from UniFi — you forget it, or replace it — the plugin deletes its Indigo device, but only after it has been missing from three checks in a row and for at least half an hour, so one odd answer from the controller cannot delete anything. An answer that lists no devices at all is never taken as everything gone, and an answer the controller sends with an error in it counts as no answer. An access point that is simply switched off stays in the controller's list, so its device is never deleted. Port devices are never deleted by the plugin.

If a trigger, schedule, action group or control page still uses the device, the plugin leaves it in place instead. The Event Log says once what still uses it, and the device's summary reads **Removed from controller (still referenced)**. Delete it yourself once nothing uses it.

You can turn both of these off in the plugin's settings.

## Switches, ports and client control

From 0.12.0 the plugin makes a **UniFi Switch** device for each switch, the same way as for access points, and keeps it with the same grace time before it reads off. A **UniFi Switch Port** device reads one port from the switch's own record each check. Its link is **up**, **down** or **unknown**. A port trigger runs only on a change between **up** and **down**: the first reading, a plugin restart, and the switch itself dropping off the controller (when every port would otherwise seem to fall) run nothing. While a switch is inside the **AP offline grace** time, for a restart or a firmware upgrade, its ports keep their last readings and only their summaries say why. When you point a port device at another switch or port, its link starts again as **unknown**, so the first reading of the new port runs no trigger either.

**Block Client**, **Unblock Client** and **Reconnect Client** send the controller's own client commands. The controller says yes whether or not it acts, so after a block or unblock the plugin reads the controller's records of every client it has seen (the only place a blocked device shows, because a blocked device is not connected) and says whether they now show the change. That read happens every five minutes, only while a UniFi WiFi Client device exists, and a failed read never stops a check. A client that is a UniFi device, the controller itself, or the computer running Indigo (found by its network and hardware addresses), is never blocked. If the plugin cannot read the Mac's own addresses, it refuses to block anything rather than risk cutting itself off.

An API key is tried first when one is set. The plugin asks the controller for its own site list with the key: a yes means the key is the sign-in and no password is sent, and a refusal (401 or 403) means the controller does not take it for these requests, so the plugin uses the username and password if it has them. A 429 is always a refusal and is never answered with a password. Nothing here has been seen on a controller yet.

## Power-cycling a PoE port

**Power Cycle PoE Port** asks a UniFi switch, or a gateway with PoE ports, to cut the power on one port for a few seconds and then turn it back on, which restarts whatever is plugged in there. It is the same as pulling the cable out and pushing it back in, without the ladder.

The plugin only asks when the port is supplying power at that moment. A port with no PoE, a port whose PoE is switched off and a port with nothing drawing power are all turned down before anything is sent, and the Event Log says why. So is a port that is the switch's own link to the rest of the network, a port that feeds another switch or gateway (everything behind it would go down too), a port the Mac running Indigo is plugged into, and any port on a switch the controller does not show as connected. An access point on a port is allowed, because restarting a stuck one is what the action is for. The port list in the action names the UniFi devices and clients on each port, so you can see what you are about to restart. The switch itself refuses a port that is not supplying power, and the plugin passes on its answer in plain words.

A UniFi switch says yes to the request whether or not it acts on it. I found that out in August 2026, when the first request to restart one of my Zigbee hubs did nothing and an identical one thirty seconds later worked. So the Event Log first says the port was **asked** to power-cycle, and the plugin then watches the next few checks of the controller, the first about 20 seconds later. Within five minutes the log says one of these:

- the port lost power and came back;
- it lost power and has not come back;
- it may have lost power, but the plugin cannot be sure that came after the request rather than just before it;
- there was no sign that it lost power at all;
- the plugin could not check, because the controller has not answered since the request.

In the last three cases, run the action again if the device is still stuck.

To tell, the plugin looks at what the switch reports about the port, and at the devices the controller places on it. Some switches report more than others.

Only one thing can prove the power went off: how long the port's own link has been up, on switches that report it. That must show the link came back more than 60 seconds after the request. The controller's figures can be up to about 30 seconds old when it hands them over, and its clock can be up to about 30 seconds out from the Mac's, and either one alone could make a link that came back just after the request look as if it came back half a minute later. A check counts from the moment the plugin asked the controller, not from when the answer came, because a UDR7 can take half a minute to answer, so this needs the device back roughly a minute and a half after the request. A time inside that margin, which could still be after the request, reads as "may have". How a port's uptime moves across a power cycle has not yet been seen on a live switch.

The switch's connect time for the port cannot prove a cycle. It records when the controller noticed the device again, which can be a minute or two after the device really came back: on the first live run, on a US-8-60W feeding a camera, it read a minute and a half after the camera was answering again. So a camera that restarted by itself just before the request could show a connect time well after it. The same goes for how long the controller says a device on the port has been connected. A newer connect time, or a device that reconnected, reads as "may have". An old one rules nothing out either: on that run it stayed months old until the controller noticed the camera. A connect time sent in milliseconds is read as such, and one that is not a number or is more than an hour ahead of the Mac's clock is ignored.

A change since the check before the request, such as the link going down where it was up, the power going off or the switch counting another link drop, is "may have" too. That check can describe the port as it was up to 30 seconds earlier, so the change may have come just before the request. If the port's own uptime shows its link has been up since before the request, a change like that counts for nothing. A link that dropped by itself just before the request and came back after it reads the same as a power cut, and nothing the switch reports can tell them apart.

On switches that give no port uptime, such as the US-8-60W, a power cycle therefore always reads "may have lost power", with what was seen in brackets. That is the honest answer, not a fault. Just before it sends the request, the plugin asks the controller once more about that one switch. That read waits five seconds at most and never signs in, and if it fails the plugin uses its last regular check. The port is checked again in that read, and the request is not sent if the port has stopped supplying power since.

What the plugin sees is the port's link going down or coming back. A link that drops by itself in the same few minutes, because the device on it restarted or a cable is loose, looks just the same. So the closing line says what was seen, in brackets, and that is all it can prove. If neither the switch nor any device on the port gives the plugin anything to go on, the Event Log says the plugin cannot confirm the power went off.

So that a trigger cannot cut a port over and over, each port is asked at most once in five minutes and four times in 24 hours. A request the switch turned away still counts toward the five minutes, though not toward the four a day. The plugin keeps those counts through a restart.

## Restarts and dropouts

The plugin notices an access point has restarted when the time since it started goes down between two checks. It ticks **Recently Rebooted** for one check, notes it in the Event Log, runs the **An Access Point Rebooted** trigger, and sends a Pushover message if you have asked for them.

An access point that stops being connected to the controller is not marked offline at once. Firmware updates restart access points one after another, and each is away for a minute or two. So the device stays on, with its summary showing what the controller says it is doing, until it has been away for the **AP offline grace** time, three minutes to start with. Only then does it go off, which is what a trigger watching for a failed access point sees.

## The settings check

At every check the plugin looks at each access point's Wi-Fi settings and notes anything on this list:

| Problem | Why it matters |
|---|---|
| **2.4 GHz channel 40 MHz wide** | 2.4 GHz only has room for three channels that do not overlap, each 20 MHz wide. A 40 MHz channel overlaps most of the band. |
| **2.4 GHz transmit power on High** | A loud access point pulls in devices from far away that would be better on a nearer one. |
| **2.4 GHz minimum signal level off** | Without it, a device can hang on to a distant access point with a weak signal. UniFi Network 10 and later have no such setting, so there it is not checked. |
| **A 2.4 GHz channel shared by more than two of your access points** | Access points on the same channel take turns, so they slow each other down. |
| **2.4 GHz busier than the utilisation warning level** | On a busy channel every device waits longer to send. The level is set in the plugin's settings, 70% to start with. |
| **5 GHz transmit power on High** | The same reason as for 2.4 GHz. |

Only access points that are online, and radios that are switched on, are checked, and only they count towards the controller's figures. 6 GHz is not checked. The results show on each access point's **Audit Flags** and **Config OK** states, the total on the controller's **Config Audit Issue Count**, and **Plugins → UniFi Health → Run WiFi Config Audit (log report)** writes them all to the Event Log.

When the check finds a problem on an access point that it had not found before, the Event Log says so and the **Config Audit Found an Issue** trigger runs. When a band has been busier than the warning level on average over the last 15 minutes, the Event Log says so and the **An AP Band Went Over the Utilisation Threshold** trigger runs.

The check only reports. It never changes a setting.

## Phone presence

A UniFi WiFi Client device turns to **home** the moment its device connects to your network. It only turns to **away** once the device has been gone for the **Presence: away after (minutes)** time, ten minutes to start with, because phones leave Wi-Fi for short spells all day to save their battery.

With no geofence switch paired, a device also has to be missing from two answers from the controller in a row before it counts as away, so the first answer after an outage or a restart cannot mark someone away on its own.

When a device you follow does change between home and away, the Event Log says so and the **A Tracked Client Arrived** or **A Tracked Client Left** trigger runs. The plugin keeps the time it last saw each device, so restarting the plugin does not make everyone leave and come home again.

## Adding the phone's location — the geofence

Wi-Fi alone can only notice that a phone has gone quiet, which is why away takes ten minutes. A phone knows when it has left home much sooner, and Apple Home can pass that on. The plugin puts the two together.

To set it up for one phone:

1. In Indigo, create a **New Device**, set **Type** to **UniFi Health** and pick **Geofence Switch**. Name it after the person, such as "Clive Geofence".
2. Make the switch visible in Apple Home. I use the HomeKitLink-Siri plugin for this.
3. In the Home app on that person's iPhone, create two automations: **when I leave home**, turn the switch off, and **when I arrive home**, turn it on.
4. Open that person's **UniFi WiFi Client** device in Indigo, choose the switch in **Geofence switch (optional)**, and click **Save**.

Any other Indigo on and off device can be chosen instead, if you already have one the phone switches. The plugin's own Geofence Switches are listed first.

From then on, the two work together like this:

| Phone on your Wi-Fi? | Geofence switch | Presence |
|---|---|---|
| Yes | On | **home** |
| Yes | Off | **home** — a location mistake cannot mark someone away while their phone is on your Wi-Fi |
| No | On | **home** — the phone has only dropped off Wi-Fi, and its location says it is still here |
| No | Off | **away**, at once, with no ten-minute wait |

The plugin acts on the switch the moment it changes, rather than at the next check. **Presence Source** shows what decided each verdict.

A switch with no reading, disabled or in error is not taken as **away**. While the controller is answering, Wi-Fi then decides: the **Presence: away after (minutes)** time runs from the later of the last sighting and the last time the switch was on, and someone already away stays away until their phone is seen on your Wi-Fi.

While the controller is not answering, the plugin cannot tell whether the phone is on your Wi-Fi, so the switch decides on its own: on is **home** and off is **away**. **Presence Source** shows **geofence** and the summary says the controller is not answering. A switch with no reading, disabled or in error decides nothing, so presence stays as it was. Nothing marks the phone as seen until the controller answers again.

If the phone's **when I leave home** automation ever fails to run, the switch stays on and the person reads as home until it is put right. I let the geofence win because a phone with Wi-Fi switched off or a flat battery at home is far more common than a failed automation.

## Pushover messages

If you tick **Pushover WiFi alerts**, the plugin sends a message through the Pushover plugin when an access point restarts, and when the controller device changes from **Connected** to **Unreachable** or **Sign-in refused**. That way you get one message saying what went wrong, rather than a message for every device that dropped off Wi-Fi because of it.

The message vibrates rather than playing a sound, and the plugin sends at most one message for the same access point, or for the controller, in any half hour.

## Keeping SQL Logger's history small

If you use SQL Logger to keep a history of your devices, it saves a row every time a device changes. Some of this plugin's states change at almost every check and are of no use in a chart, so the plugin adds them to each device's SQL Logger skip list:

- on the controller, the three lists kept as text — **Wi-Fi Generation Mix**, **Worst Clients** and **RF Neighbourhood** — and three that change with every live event, **Last Controller Event**, **Controller Events Today** and **Last Controller Event (epoch)**
- on each access point, **Uptime**, **Connected Clients** and **Summary**
- on each UniFi Switch, **Uptime** and **Summary**
- on each UniFi Switch Port, **Summary**
- on each UniFi WiFi Client, **Last Seen (epoch)**

So if you want a chart of a switch's uptime, take it off that device's skip list in SQL Logger.

Anything you had already told SQL Logger to skip stays skipped, and a device you told it to ignore completely stays ignored. The controller's readings also go in together at each check, so SQL Logger saves one row per check rather than one for each reading.
