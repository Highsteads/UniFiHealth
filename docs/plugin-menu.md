---
title: The plugin menu
nav_order: 7
---

# The plugin menu

These are under **Plugins → UniFi Health**.

| Menu item | What it does |
|---|---|
| **Discover / Create AP, Switch and Gateway Devices** | Creates a device for any access point, switch or gateway that does not have one yet, and says in the Event Log how many it made. It works even when the **Auto-create** settings are unticked, so you can leave those off and add new ones when you choose. |
| **Add Port Devices for a Switch...** | New in 0.12.0. Pick a controller and a switch or gateway, then make a **UniFi Switch Port** device for every port that can supply PoE, every port with a link now, or every port. Ports that already have a device are left alone. The Event Log says how many were made. |
| **Create Devices for All Clients...** | New in 0.14.0. With **List only** ticked, which is how it starts, it writes to the Event Log every client connected now that has no **UniFi WiFi Client** device, and makes nothing. Untick it and choose the item again to make them all. **Built from the documents, not yet proven.** |
| **Show a Device's Record in the Log...** | New in 0.14.0. Pick an access point, switch, gateway or client, and the plugin writes what the controller says about it to the Event Log, so you can send it in when the plugin does not yet know your model. Before it is written, passwords, passphrases, keys (any field named key or ending in key), tokens, serial numbers and every field starting `x_` are removed, and so are map positions. Each MAC address keeps only its first half, the maker's part, such as `aa:bb:cc:xx:xx:xx` (or `aabbccxxxxxx` when written without colons), each address only its first two numbers, such as `192.168.x.x`, and an IPv6 address only its first group. Names are kept, so read it through before you post it. |
| **Run WiFi Config Audit (log report)** | Writes the results of the settings check to the Event Log — one line per access point, either **OK** or the problems found, and any 2.4 GHz channel shared by more than two of your access points. [How it works](how-it-works.md) lists what it checks. It uses the results of the last check, so it takes no time. |
| **Preview Minimum RSSI...** | Shows which devices would be cut off if you set a minimum signal level. It changes nothing. See below. |
| **Apply Minimum RSSI...** | Asks the controller to set a minimum signal level on every access point of the controller you choose. See below. |
| **Show Event Stream Status** | Writes to the Event Log, for each controller, whether the live event stream is connected and since when, how many events were handled today, how many messages of each kind the controller has sent, and the event names the plugin does not know yet. It is what to send when reporting how the stream behaves on your controller. See [Live events](event-stream.md). |
| **Test Connection** | Writes the plugin's version and details of your Mac and Indigo to the Event Log, then asks each controller for its devices and says whether that worked, with how many access points and connected devices it found. |
| **Show Plugin Info** | Writes the plugin's version and details of your Mac and Indigo to the Event Log, which is useful to include if you ask for help on the Indigo forum. |

## Minimum RSSI

**RSSI** is the signal level a device reaches an access point with, measured in dBm, where -50 is strong and -80 is weak. An access point with a **minimum RSSI** cuts off any device whose signal falls below that level.

It does not move a device to a nearer access point. It just cuts it off, and if the access point that cut it off is already the nearest one, the device reconnects and is cut off again. That is why the preview comes first.

### Preview Minimum RSSI

Choose the **UniFi Controller**, or leave it at **Every controller**, then the **Band** — 2.4, 5 or 6 GHz — and the **Minimum RSSI (-94 to -60 dBm)**, which starts at -70. A level outside that range is turned down before anything is read. The Event Log then lists every Wi-Fi device on that band whose signal is at or below that level, weakest first, with the access point it is on, and how many there are. A device the controller gives no signal figure for is listed on its own, because the preview cannot say what would happen to it. If none would be cut off, it says so. If no controller could be read, it says the preview cannot tell. Nothing is sent to the controller.

### Apply Minimum RSSI

Choose the **UniFi Controller**, or leave it at **Every controller**, then the **Band** and the **Minimum RSSI (-94 to -60 dBm)**. Two tick boxes finish it off:

- **Enable the threshold** — ticked, the level is switched on. Unticked, the value is stored and switched off.
- **Dry run** — ticked, the Event Log says what would change on each access point and nothing is sent. It is ticked to start with, so untick it only once you have seen what it would do.

For each access point, the plugin reads its settings, changes only the one value, sends them back, and reads them again to check the controller really kept the change. The Event Log gives a line per access point and a total of those changed (or, on a dry run, those that would change), those already right and those that failed. An access point the controller did not change is reported as a failure, never as a success, and one the controller took but that could not be read back is counted as probably changed.

UniFi Network 10 and later have no minimum signal level on each access point. 2.4 GHz has none at all, and for 5 and 6 GHz it is set on each Wi-Fi network in the UniFi Network app. On those versions the plugin checks the controller's version first, says so in one line, and sends nothing. The preview still works, and adds the same note. On older versions all three bands can be set. That part is **built from the documents, not yet proven**, because this house runs UniFi Network 11. A report from anyone running UniFi Network 9 or earlier would be welcome.
