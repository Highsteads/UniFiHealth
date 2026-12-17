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
| **Locate Switch (flash its light)** and **Stop Locating Switch** | New in 0.14.0, on a **UniFi Switch** device. The same as the access point's Locate. |
| **Light On**, **Light Off** and **Light Follows the Site Setting** | New in 0.14.0, on an access point or switch. Turns that device's light on or off, or hands it back to the site's own light setting. The plugin reads the device back and says whether the controller kept it. One device's light is changed at most once a minute. |
| **Restart Switch** | New in 0.14.0, on a **UniFi Switch** device. Everything on the switch loses its connection for a minute or two. It is refused for a switch that is also the router or sits at the controller's address, one the controller does not show as connected, one that other switches hang from (the Event Log names them, and you can still restart it from UniFi Network), and one the computer running Indigo reaches the controller through. When the controller does not say which switch the computer is plugged into, the restart is refused too, because the plugin cannot rule out cutting itself off; restart that switch from UniFi Network instead. Any one switch is restarted at most once in ten minutes. |
| **Disable Access Point** and **Enable Access Point** | New in 0.14.0. A disabled access point stops serving Wi-Fi until it is enabled. Disable is refused for the only access point the controller shows as connected, a console that is also the router, and the access point the computer running Indigo uses, and the Event Log says what it cut off, such as `This cuts off 3 clients`. One access point is disabled at most once in ten minutes; Enable is never held back. |
| **Turn This Port Off** and **Turn This Port On** | New in 0.15.0, on a **UniFi Switch Port** device. **Turn Switch Port Off** and **Turn Switch Port On** do the same for a switch and port you pick from the controller's lists, like **Power Cycle PoE Port**. Off cuts whatever is plugged into the port until it is turned on again. The plugin reads the switch's port settings fresh, changes only that one port's entry and sends the list back, so other ports, and the port's own network and VLAN settings, are left exactly as they were. It never changes a port profile. Then it reads the switch back and says in the Event Log what the controller now shows. Off is refused for any port on the router, the switch's own uplink, a port with another UniFi device behind it (an access point, switch or gateway, found from the device's own uplink, the switch's downlink and LLDP lists, the port's last connection and its address table), a port the computer running Indigo or the controller reaches the network through, and while the controller does not say where the computer running Indigo is plugged in. A port with a MAC address list is refused both ways, because this would change that list's setting. Change it in UniFi Network instead. A port is turned off at most once in ten minutes. On is never held back by the other checks: only a port on the router, **Never change the network**, or a controller that is not answering, stops it. *Built from the documents, not yet proven.* |
| **Set This Port's PoE Mode** and **Set Switch Port PoE Mode** | New in 0.15.0. Sets one port's PoE to **Off**, **Automatic** (standard PoE, which powers only a device that asks for it) or **Passive 24 V**. The dialog offers only what the port can do: no PoE choices for a port that cannot supply power, and Passive 24 V only on a port that has it. Passive 24 V is always on and can damage a device that does not expect it. Off and Passive 24 V have the same checks and ten-minute limit as **Turn Port Off**. Automatic on a port whose PoE is off restores, so only a port on the router, **Never change the network** or a controller that is not answering stops it. Automatic on a port now on Passive 24 V or passthrough can leave a device that never asks for power without it, so it has the same checks and ten-minute limit as Off. Only that one port's PoE setting is changed, read back and reported. *Field measured here, write not yet proven*: the PoE mode was read on a real US-8-60W, but no change has been sent to one yet. |
| **Show This Device's Record in the Log** | New in 0.14.0, on an access point, switch, gateway or client. The same as the menu item of that name. |
| **Refresh UniFi Data Now** | Checks the controller straight away rather than waiting for the next check. |

Every action here apart from **Refresh UniFi Data Now** changes something on the controller: the access point actions, the switch actions (locate, light, restart), the power-cycle actions, the port off, on and PoE mode actions, and the client actions. So the account the plugin signs in with must be allowed to manage devices. The Event Log says whether each one was sent, and gives the controller's reply in plain words if it was turned away. If the controller's reply was lost on the way back, the Event Log says the action **may have** been carried out, and the plugin reads back what happened rather than sending it again. None of them is sent while the controller is refusing sign-ins, or while it is not answering its checks.

If you choose a device that cannot take the action, such as a WiFi Client device with no proper hardware address or a port device with no port chosen, the action's dialog says so in words.

**Power Cycle PoE Port** is **Proven here** on a UniFi US-8-60W: on 8 December 2026 the switch accepted the request and the port really did cycle, restarting the camera on it. The request is the one my own house script has used on a UniFi US-24 switch since August 2026. Other UniFi switches and gateways with PoE ports are **built from the documents, not yet proven**. If you use it on one, a line in the forum saying how it went would be welcome.

The 0.14.0 switch and access point actions are **built from the documents, not yet proven**: Locate and Restart use the controller's documented commands, and the light and Disable follow the way durosity's and kw123's UniFi plugins set them. The Event Log says so the first time one is used. The light actions and **Show This Device's Record in the Log** list every UniFi Health device, because Indigo cannot list two kinds at once, so choosing the wrong kind is refused when you save, and again in the Event Log if it runs.

While the plugin's **Never change the network** setting is ticked, every action that changes something is refused before anything is sent, and the Event Log says so.

The 0.15.0 port actions are **not yet proven** on a real switch. Turning a port off follows Home Assistant's UniFi library (aiounifi, MIT), which sets the port's own port security with no allowed device. Durosity's plugin uses another field for the same thing, and how UniFi Network 11 stores a port turned off has not been seen here, because no port in this house is off. The PoE mode field is the one this house's US-8-60W shows, but no change has been sent to it yet. The Event Log says so the first time one is used. If you use one, a line in the forum or on GitHub saying how it went would be welcome, and **Show This Device's Record in the Log** on the switch afterwards shows what the controller stored.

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
| **The Internet Line Was Lost** and **The Internet Line Came Back** | New in 0.14.0. Once, when the controller's internet check goes from **ok** to **error**, or back, and has stayed that way for two checks in a row, so one bad check or a line that drops for a moment runs neither. A reading such as **warning** says nothing either way, runs neither, and starts the two checks again. The first reading after the plugin or the controller device starts only sets the starting point, so a line that was already down when Indigo started runs nothing. |
| **A Firmware Update Is Waiting (access point, switch or gateway)** | New in 0.14.0. Once, when the controller starts showing a firmware update for a device. An update already waiting when the plugin starts runs nothing. |
| **A Client Joined the Network** | New in 0.14.0. When a device appears in the controller's client list that was not in it at the last check. You can give a Wi-Fi network's name, so it runs only for that network, and **Only new clients** (ticked to start with) runs it only for a device the network has never seen before, going by UniFi's own first-seen time. When more than ten devices join in one check, which happens when an access point comes back, only never-seen ones count. The controller device's **Last Client to Join** states say who it was; they change for a device never seen before, or one a **A Client Joined the Network** trigger is set to run for. A new device gets a line in the Event Log, and a known one coming back only a debug line. |
| **A Client Is Below the Satisfaction Threshold (runs at every check)** | At each check while a UniFi WiFi Client device is connected with a satisfaction score below the **Satisfaction warning threshold** setting. It can also run once in between, when that client's geofence switch changes, because the plugin then looks again at the last check's reading. A device the controller gives no score, which is usual for one on a cable, never runs it. |

New in 0.14.0: every trigger about one device can be set to one device, or left on **any**. The access point triggers list access points, the client triggers clients, the controller triggers controllers, and the firmware trigger access points, switches and gateways. The two port triggers keep their port list, and triggers made before 0.14.0 still run for any device. The new triggers are **built from the documents, not yet proven**. The Event Log names the access point and the problem each time one of the two settings check triggers runs.

## Live event triggers

The triggers whose names start **Live Event:** run from the controller's live event stream rather than from the regular checks: a device restarted, lost contact or came back, firmware updated, a device adopted, a switch overheating, a PoE overload, a rogue access point or DHCP server, radar, interference, a port blocked to stop a loop, an internet port failing over or coming back, a client roaming, a threat alert, an administrator signing in, and a controller update. There are eighteen, each can be set to one device, and each runs once for each event the controller sends. They are all **built from the documents, not yet proven**. [Live events](event-stream.md) lists every one and says how the stream works.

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
