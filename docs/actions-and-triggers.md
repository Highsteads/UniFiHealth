---
title: Actions and triggers
nav_order: 5
---

# Actions and triggers

## Actions

Add these to an action group, a schedule or a trigger. They are under **Device Actions** in the UniFi Health section of the action list.

| Action | What it does |
|---|---|
| **Restart Access Point** | Tells the controller to restart the access point you choose. Devices on it drop off for a minute or two and reconnect. It is refused for a console that is also your router, such as a Dream Router or Dream Machine, which has an access point device of its own: restarting it would restart the router, the controller and your internet connection with it. It is also refused for an access point the controller does not show as connected, and for one already asked to restart in the last ten minutes. |
| **Locate Access Point (flash LED)** | Makes the access point's light flash so you can pick it out, which helps when several look the same. |
| **Stop Locating Access Point** | Stops the flashing. |
| **Set Access Point Transmit Power** | Sets one band (2.4, 5 or 6 GHz) on the access point you choose to Auto, Low, Medium, High, or Custom with a figure in dBm. The access point restarts that radio, so its devices reconnect within a minute or two. The plugin reads the setting back and says in the Event Log whether the controller kept it. A band you have switched off is left off. One band of an access point is changed at most once in five minutes. |
| **Power Cycle PoE Port** | Asks a UniFi switch, or a gateway with PoE ports, to cut the power on one port for a few seconds, which restarts whatever is plugged in there. Pick the switch or gateway, then the port: the list shows each port with the UniFi devices and clients the controller says are on it and whether it is supplying power. A port that is not supplying power is turned down, and so is the switch's own uplink, a port that feeds another switch or gateway, and the port the Mac running Indigo is plugged into. The dialog says why, in words, before you save. The Event Log says the port was asked, then within five minutes whether it was seen to lose power and come back. [How it works](how-it-works.md#power-cycling-a-poe-port) has the detail. |
| **Power Cycle This Port (PoE)** | New in 0.12.0, on a **UniFi Switch Port** device. The same as **Power Cycle PoE Port** for that device's own switch and port, with the same checks, limits and follow-up. |
| **Block Client** and **Unblock Client** | New in 0.12.0, on a **UniFi WiFi Client** device. Blocks the device from the whole network, or lets it back on. A UniFi device on your network, the controller, and the computer running Indigo, are never blocked, because that would cut the network or the plugin's own link. If the plugin cannot tell whether a client is the computer running Indigo, it does not block it. After the controller says yes, the plugin reads its records back and says whether they now show the change. Each is sent at most once a minute for a device. |
| **Reconnect Client (drop and rejoin Wi-Fi)** | New in 0.12.0, on a **UniFi WiFi Client** device. Makes a Wi-Fi device drop off and rejoin, which can clear a stuck connection. It is refused for a device on a cable or not connected. The controller says yes whether or not the device was on Wi-Fi, so watch the device's status to see it happen. Sent at most once a minute for a device. |
| **Refresh UniFi Data Now** | Checks the controller straight away rather than waiting for the next check. |

Every action here apart from **Refresh UniFi Data Now** changes something on the controller: the four access point actions, the two power-cycle actions and the three client actions. So the account the plugin signs in with must be allowed to manage devices. The Event Log says whether each one was sent, and gives the controller's reply in plain words if it was turned away. If the controller's reply was lost on the way back, the Event Log says the action **may have** been carried out, and the plugin reads back what happened rather than sending it again. None of them is sent while the controller is refusing sign-ins, or while it is not answering its checks.

If you choose a device that cannot take the action, such as a WiFi Client device with no proper hardware address or a port device with no port chosen, the action's dialog says so in words.

**Power Cycle PoE Port** is **Proven here** on a UniFi US-8-60W: on 8 December 2026 the switch accepted the request and the port really did cycle, restarting the camera on it. The request is the one my own house script has used on a UniFi US-24 switch since August 2026. Other UniFi switches and gateways with PoE ports are **built from the documents, not yet proven**. If you use it on one, a line in the forum saying how it went would be welcome.

The three client actions and **Power Cycle This Port (PoE)** are **built from the documents, not yet proven**: they follow the controller's documented fields and commands as other projects' tests record them. If you use one, a line in the forum or on GitHub saying how it went would be welcome.

**Send Status Request** on an access point or a UniFi WiFi Client also checks the controller straight away.

A **Geofence Switch** answers Indigo's standard **Turn On**, **Turn Off** and **Toggle**, which is how Apple Home switches it. It only changes its own state.

## Triggers

To use one, create a new trigger, set its type to **UniFi Health**, and choose the event. Then add whatever you want to happen.

| Trigger | When it runs |
|---|---|
| **An Access Point Rebooted** | Once, when the plugin sees an access point has restarted. |
| **The UniFi Controller Is Unreachable (runs at every check)** | At each check while the controller device shows **Unreachable**, and once when it first shows **Sign-in refused**. A controller that was **Connected** only turns **Unreachable** after three checks in a row get no answer. A controller that shows **Not configured** does not run it. |
| **Config Audit Found an Issue (wrong setting / over-powered AP)** | Once, when the settings check finds a problem on an access point that it had not found before. It does not run again while the problem stays, or when the plugin restarts. A busy channel is left to the next trigger. |
| **An AP Band Went Over the Utilisation Threshold** | Once, when a band on an access point has been busier than the **Utilisation warning threshold** setting, on average, over the last 15 minutes. It can run again once that average has dropped 10 points below the threshold. |
| **WLAN Subsystem Health Not OK (runs at every check)** | At each check while UniFi gives a verdict on your Wi-Fi that is not **ok**, such as **warning** or **error**. A site with no access points, or a check where UniFi gives no verdict or **unknown**, does not run it. |
| **A Tracked Client Arrived (presence became home)** | When a UniFi WiFi Client device changes from away to home. |
| **A Tracked Client Left (presence became away)** | When a UniFi WiFi Client device changes from home to away. |
| **A Switch Port Lost Its Link** | New in 0.12.0. When a **UniFi Switch Port** device's link goes from up to down. You can choose one port or any port. It does not run for a first reading, or when the switch drops off the controller and its ports become unknown. |
| **A Switch Port Link Came Back** | New in 0.12.0. When a port's link goes from down to up. The same choices. |
| **A Client Is Below the Satisfaction Threshold (runs at every check)** | At each check while a UniFi WiFi Client device is connected with a satisfaction score below the **Satisfaction warning threshold** setting. It can also run once in between, when that client's geofence switch changes, because the plugin then looks again at the last check's reading. A device the controller gives no score, which is usual for one on a cable, never runs it. |

The two port triggers can be set to one port. The others do not say which device caused them. Where that matters, use one of Indigo's own device state triggers instead, which you can point at a single device — for example a trigger on an access point's **Device State**, or on a client's **Presence (home/away)** becoming **away**. The Event Log names the access point and the problem each time one of the two settings check triggers runs.

## Other useful device state triggers

Every state on the [Your devices](devices.md) page can be used in an Indigo device state trigger. A few that are handy:

- an access point's device turning off, which happens once it has been away for longer than the **AP offline grace** setting
- a WiFi Client's **Blocked on the Controller** becoming true, together with **Blocked State Known** being true
- the controller's **APs Needing Firmware Update** going above zero
- an access point's **Uplink Below Capability** becoming true
- the controller's **WAN/Internet Status** changing from **ok**

## Raising or lowering an access point's power

More power is not always better. On 2.4 GHz, a loud access point makes devices cling to it when a nearer one would serve them better, and it adds to the noise every other access point has to work through. The settings check flags **2.4GHz TX power High** for that reason.

Raise it when a device that cannot move has a weak signal from the nearest access point. Remember that this only makes the access point louder: a small device such as a smart plug still sends back at its own fixed power, so the link the other way does not improve. Check the device's own signal reading afterwards, and put the band back to **Auto** if nothing changed.
