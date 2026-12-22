---
title: Your devices
nav_order: 3
---

# Your devices

The plugin has seven kinds of device. It creates the controller, access point, switch and gateway devices for you, and you add the others for the things you want to follow. This page explains what each one shows.

A few words come up again and again:

- **Channel utilisation** is how much of the time a Wi-Fi channel is busy, as a percentage. The busier it is, the longer each device waits its turn.
- **Satisfaction** is UniFi's own score for how well a device's connection is working, where 100 is perfect.
- **Signal** is measured in dBm, a negative number where closer to zero is stronger. Around -50 is a strong signal, and below about -75 a device will struggle.

The states below are listed by the names Indigo shows when you build a trigger or a control page.

## UniFi Controller

One for your controller. The device list shows **Connected**, **Sign-in refused** when the controller turns the username and password away, **Unreachable** when the plugin cannot reach it or it has not answered three checks in a row, or **Not configured** when the device was saved without its address or sign-in details. A device that shows **Not configured** is left alone until you fill them in.

### The whole network

| Shown as | What it means |
|---|---|
| **Controller Status** | **Connected**, **Sign-in refused**, **Unreachable** or **Not configured**. This is what the device list shows. |
| **Is UniFi OS** | Ticked for a UniFi console such as a Dream Machine or Dream Router, unticked for the older UniFi Network application. |
| **Controller Version** | The version of the UniFi software on the controller, read each time the plugin starts. |
| **WLAN Health** | UniFi's own verdict on your Wi-Fi as a whole — **ok** when all is well, and **unknown** when UniFi gives none. |
| **Number of APs** | How many access points the controller has. |
| **Number of Clients** | How many devices are connected, wired and wireless together. |
| **Worst AP Utilisation %** | The busiest channel on any band of any access point, counting only access points that are online and radios that are switched on. |
| **Worst Client Satisfaction** | The lowest satisfaction score of any Wi-Fi device. Devices on a cable are left out. When no Wi-Fi device has a score, the last figure stays. A controller that has never had a score reads 0 until the first one comes. |
| **Config Audit Issue Count** | How many problems the settings check found across the access points that are online. [How it works](how-it-works.md) lists what it checks. |

### Your internet connection

| Shown as | What it means |
|---|---|
| **WAN/Internet Status** | UniFi's verdict on your internet connection — **ok** when it is working. |
| **Public WAN IP** | The address the rest of the internet sees your home as. |
| **Internet Latency (ms)** | How long, in thousandths of a second, it takes to reach the internet and back. |
| **Internet Drops** | How many times UniFi has counted the internet dropping. |
| **Speedtest Down (Mbps)** and **Speedtest Up (Mbps)** | The result of the last internet speed test your UniFi gateway ran, in megabits a second. The gateway only runs these if speed tests are turned on in UniFi. |
| **Speedtest Result** | The gateway's own word for that speed test, from 0.10.0. "Error" means the test failed, and the two speeds above then read 0. It is blank if your controller does not send a word. From 0.10.1, if the newest test failed on an internet port you do not use and the line in use measured a speed in the same run, the speeds, the age and this state are that working test's. The gateway's stored tests carry no word of their own, so in that case the plugin writes **Success** itself. |
| **Speedtest Age (hours)** | How long ago that speed test ran. It shows -1 if there has never been one. |
| **Gateway CPU %** and **Gateway Memory %** | How hard your UniFi gateway, the box that joins your home to the internet, is working. |

### Live events

These five are filled in from the controller's live event stream, which [Live events](event-stream.md) explains. Built from the documents, not yet proven.

| Shown as | What it means |
|---|---|
| **Event Stream State** | **connecting** before the first connection, **connected**, **reconnecting** after a drop, **off** when **Listen for controller events** is unticked, or **not supported** when the controller refuses the stream. |
| **Event Stream State Since** | When it changed to that. |
| **Last Controller Event** | The newest event in plain words, such as "Garage Switch restarted." |
| **Controller Events Today** | How many events have arrived since midnight. |

The fifth, **Last Controller Event (epoch)**, is the plugin's own note of how far it has read, so that an event is never handled twice.

### Connected devices

| Shown as | What it means |
|---|---|
| **Wired Clients** and **Wireless Clients** | How many devices are connected by cable, and by Wi-Fi. |
| **Legacy (a/b/g) Clients** | How many Wi-Fi devices use the oldest standards, 802.11a, b or g. They take far longer to send the same data, which leaves less time on the channel for everything else. |
| **Wi-Fi Generation Mix (JSON)** | How many devices use Wi-Fi 7, 6, 5, 4 and the older standards, as a short list of text for a dashboard or script. |
| **Worst Clients (JSON)** | The six Wi-Fi devices with the lowest satisfaction, with their signal and access point, as a short list of text. |
| **APs Needing Firmware Update** | How many access points have a firmware update waiting. |

### The neighbours

| Shown as | What it means |
|---|---|
| **Neighbour APs Visible** | How many Wi-Fi networks your access points can hear that are not yours — usually the neighbours'. Each one counts once, however many of your access points hear it. |
| **RF Neighbourhood (JSON)** | How those neighbouring networks are spread across the 2.4 GHz channels, and how many are on 5 GHz and on 6 GHz, as a short list of text. The band of each is read from the controller's own band field where it gives one, and from the channel otherwise. *Built from the documents, not yet proven.* |

## UniFi Access Point

One for each access point, created by the plugin. Its name is **UniFi AP** followed by the access point's name in UniFi, and it follows that name: if you rename the access point in UniFi, the Indigo device is renamed to match, and if you rename the Indigo device yourself, the plugin puts the UniFi name back at the next check.

The device list shows a short summary of the 2.4 GHz radio, such as `2.4: ch6 20MHz 35%` — the channel, its width and how busy it is — followed by, for example, `2 settings to check` when the settings check has found problems on that access point. A part the controller did not send is left out rather than shown as a question mark, and an access point with no 2.4 GHz radio says `No 2.4 GHz radio`.

The device is on while the access point is connected to the controller, and goes off, showing **Offline**, once it has been away for longer than the **AP offline grace** setting — three minutes to start with. While it is within that grace time, for a restart or a firmware update, the summary shows what the controller says it is doing, such as **Upgrading...**, and the device stays on. An access point that was already **Offline** when the plugin restarts stays off, rather than coming back on until the next check.

### The access point itself

| Shown as | What it means |
|---|---|
| **Summary** | The line the device list shows, described above. |
| **Model** | The model, such as **U6-LR** or **UAP-AC-Lite**. |
| **Model code (raw UniFi)** | The short code UniFi uses for the model. Some are misleading — UniFi's code for the UAP-AC-Lite is **U7LT**, which has nothing to do with Wi-Fi 7 — so **Model** is the one to read. |
| **Device State** | What the controller says the access point is doing: **Connected**, **Upgrading**, **Provisioning**, **Offline** and so on. |
| **Uptime (s)** | How long since the access point last started, in seconds. |
| **Recently Rebooted** | Ticked for one check after the plugin sees the access point has restarted. |
| **Total Clients** | How many devices are connected to its Wi-Fi radios. Anything on a cable, as into a router, is not counted. |
| **Firmware Version** and **Firmware Update Available** | The firmware it runs, and whether UniFi has a newer one for it. |
| **CPU %**, **Memory %** and **Load Average (1m)** | How hard the access point is working. |
| **Throughput (kB/s)** | How much data it is passing, in kilobytes a second. |

### Its network cable

| Shown as | What it means |
|---|---|
| **Uplink Type** | How it connects to the rest of your network — **wire** for a cable, or **wireless** for an access point that links over Wi-Fi. |
| **Uplink Speed (Mbps)** | The speed its cable is running at. |
| **Uplink Max Speed (Mbps)** | The fastest its network socket can run. |
| **Uplink Below Capability** | Ticked when the cable is running slower than the access point could manage — a 2.5 gigabit access point stuck at 1 gigabit, for instance. A tired cable or a slower switch port is the usual cause. |
| **Uplink Switch** and **Uplink Switch Port** | The switch and port it is plugged into. |

### Each band

The same states appear for 2.4 GHz, 5 GHz and 6 GHz, where the access point has that band.

| Shown as | What it means |
|---|---|
| **Channel** | The channel the radio is using now. |
| **Width (MHz)** | How wide the channel is. |
| **Utilisation %** | How busy the channel is. |
| **Clients** | How many devices are connected on that band. |
| **TX Power** | The transmit power setting, such as **high**, **medium** or **auto**. 2.4 and 5 GHz only. |
| **Satisfaction** | The satisfaction of the devices on that band. 2.4 and 5 GHz only. |
| **2.4GHz Min-RSSI Enabled** | Whether the 2.4 GHz radio is set to drop devices whose signal falls below a set level. UniFi Network 10 and later have no such setting, so there it only shows what an older version left behind. |
| **Co-channel Neighbour APs (2.4GHz)** | How many of the neighbours' networks are on the same 2.4 GHz channel as this one. Where the controller says which of your access points heard each neighbour, it is what this access point hears, and otherwise what all of them hear. *Built from the documents, not yet proven.* |

### The settings check

| Shown as | What it means |
|---|---|
| **Config OK (audit)** | Ticked when the settings check found nothing wrong with this access point. |
| **Audit Flags** | The problems it found, such as `2.4GHz width 40MHz (use 20)` or `2.4GHz ch6 shared by 3 APs`. Empty when there are none. |
| **Connected Clients (JSON)** | The Wi-Fi devices on this access point, with their band, signal and satisfaction, as a short list of text. My Dashboards plugin shows it as a list. |

## UniFi Switch

New in 0.12.0. One for each UniFi switch, created by the plugin (untick **Auto-create switch devices** in the plugin's settings to stop that, or choose **Discover / Create AP and Switch Devices** to make them when you choose). Its name is **UniFi Switch** followed by the switch's name in UniFi. The device is on while the switch is connected, and goes off, showing **Offline**, once it has been away for longer than the **AP offline grace** setting. A switch the controller lists with no state at all counts as not connected. **Built from the documents, not yet proven** on this house: it follows the controller's documented fields and commands as other projects' tests record them. If you use it, a line in the forum or on GitHub saying how it went would be welcome.

| Shown as | What it means |
|---|---|
| **Summary** | The line the device list shows: the ports with a link, the PoE power in use and any warning. |
| **Switch State** | What the controller says the switch is doing, such as **Connected** or **Upgrading**. |
| **Model code (raw UniFi)** | The short code UniFi uses for the model. |
| **Uptime (s)** and **Recently Rebooted** | How long since it started, and ticked for one check after the uptime went back to the start. |
| **Firmware Version** and **Firmware Update Available** | The firmware it runs, and whether UniFi has a newer one. |
| **CPU %**, **Memory %** and **Load Average (1m)** | How hard it is working, where the switch reports it. |
| **Has Temperature Sensor**, **Temperature (C)** and **Overheating** | Its temperature, for the models that have a sensor. |
| **Number of Ports**, **Ports With a Link** and **Ports Supplying PoE** | The port counts. |
| **PoE Power Supplied (W)**, **PoE Budget (W)** and **PoE Budget Used %** | The power it is giving out, the most it can give, and the share used. |
| **Total Clients** | How many devices are connected through it. |
| **Uplink Speed (Mbps)**, **Uplink Max Speed (Mbps)** and **Uplink Below Capability** | The speed of the link up to the rest of the network, the fastest it could run, and ticked when it runs slower. |
| **Uplink Device** and **Uplink Device Port** | The device and port at the other end. |
| **Light Setting (on, off or default)** and **Disabled in UniFi** | New in 0.14.0. The switch's light, where **default** means it follows the site's own setting, and whether it is disabled in UniFi. Shown only when the controller sends them. |

## UniFi Gateway

New in 0.14.0. One for each UniFi gateway, made by the plugin like the switches (untick **Auto-create gateway devices** in the plugin's settings to stop that, or use **Discover / Create AP, Switch and Gateway Devices**). A console that is also your router, such as a Dream Router or Dream Machine, gets one as well as its access point device. Its name is **UniFi Gateway** followed by its name in UniFi. It only reads: nothing on this device changes the gateway. The device is on while the gateway is connected, and goes off after the **AP offline grace** time, like a switch. **Proven here** on a UniFi Dream Router 7 on 16 December 2026: it showed the line up on WAN 1 at 1 Gb/s, WAN 2 down, CPU and memory use, the CPU temperature, uptime and firmware, matching UniFi Network. Other gateways, and the cellular backup readings, are **built from the documents, not yet proven**: those field names come from a gateway row recorded in aiounifi's tests. A line in the forum or on GitHub saying how it went on yours would be welcome, and **Show a Device's Record in the Log** gives the details to send.

| Shown as | What it means |
|---|---|
| **Summary** | The line the device list shows: which internet port is in use and the hottest temperature. |
| **Gateway State** | What the controller says the gateway is doing, such as **Connected** or **Upgrading**. |
| **Internet Port In Use** | **WAN 1** or **WAN 2**, worked out from the port the gateway says carries its traffic, or **unknown** when it does not say. |
| **Internet Ports** | How many internet ports the gateway reports. |
| **WAN 1** and **WAN 2**, each with **Present**, **Up**, **Address** and **Speed (Mbps)** | Each internet port: whether the gateway has it, whether it has a link, its address, its speed, and a line in words such as `WAN 1 is up at 1 Gb/s`. |
| **Internet Link Speed (Mbps)** and **Internet Port Up For (s)** | The speed of the port in use and how long it has been up. |
| **CPU %** and **Memory %** | How hard it is working. A figure the gateway does not send keeps its last reading. |
| **CPU Temperature (C)**, **Board Temperature (C)**, **Hottest Temperature (C)** and **Temperatures** | Its temperature sensors, and a line naming each one. |
| **Uptime (s)** | How long since it started. |
| **Firmware Version**, **Firmware Update Available** and **Firmware Version Waiting** | The firmware it runs and the one UniFi has ready. |
| **Cellular Backup** states | Present, state, carrier, technology (such as 5G) and signal, when a UniFi mobile backup is fitted. These follow the field names in durosity's UniFi plugin and have not been proven here: the Event Log says so the first time they appear. |

## UniFi Switch Port

New in 0.12.0. One for each port you choose on a switch or gateway. Make them from **Plugins → UniFi Health → Add Port Devices for a Switch...**, which makes one for every PoE port, every port with a link now, or every port, and leaves ports that already have one. Or create a **UniFi Switch Port** device by hand and pick the switch and port from the controller's lists. The plugin never makes port devices by itself, because each adds states and you choose which ports matter. **Built from the documents, not yet proven** on this house: it follows the controller's documented fields and commands as other projects' tests record them. If you use it, a line in the forum or on GitHub saying how it went would be welcome.

The device is on while the port has a link. When the switch is not connected, or the controller does not list the port, the link reads **unknown** and the device is off, and no trigger runs, because the controller's port readings for a switch that is not connected are old. While the switch is inside the **AP offline grace** time the port keeps its last readings and its summary says why. If you point the device at another switch or port, its link starts again as **unknown**, so the old port's reading never sets off a trigger.

| Shown as | What it means |
|---|---|
| **Summary** | The line the device list shows: link speed, PoE power and who is on the port. |
| **Link State (up/down/unknown)** | What the link is doing. The two link triggers run on a change between **up** and **down**. |
| **Port Name**, **Switch Name** | The port's name in UniFi and the switch it is on. |
| **Link Speed (Mbps)** and **Port Maximum Speed (Mbps)** | The speed it runs at and the fastest its connector allows, where the controller says. |
| **Running Below Port Capability** | Ticked when a gigabit port has linked at 100 Mb/s or less. A tired cable or the device at the other end is the usual cause. |
| **Full Duplex** and **Is the Switch's Uplink** | Whether it sends and receives at once, and whether it is the switch's link to the network. |
| **Can Supply PoE**, **PoE Mode**, **Supplying PoE Now** and **PoE Power (W)** | The port's power, where it has any. |
| **Port Turned On** | New in 0.15.0. Off when the controller shows the port switched off, by **Turn This Port Off** or in UniFi Network. *Built from the documents, not yet proven*: no port in this house is switched off, so how UniFi Network 11 shows one has not been seen. |
| **PoE Mode (in words)** | New in 0.15.0. The PoE mode as a person says it: **automatic**, **off**, **passive 24 V**, **passthrough**, or **no PoE** on a port that has none. **PoE Mode** keeps the controller's own word (auto, off, pasv24), so existing triggers on it still work. *Field measured here*, on a US-8-60W. |
| **Receive Rate (kB/s)** and **Transmit Rate (kB/s)** | Traffic now, in kilobytes a second. |
| **Errors (receive + transmit)** and **Link Down Count** | Errors the switch counted, and how many times the link has gone down. |
| **Clients on the Port** | The devices the controller says are on it, by name. |

## UniFi WiFi Client

One for each device you choose to follow, such as a phone or a smart plug. You add these yourself — [Getting started](getting-started.md) shows how.

The device is on while the device is connected to your network. The device list shows a summary in words, such as `Home, -48 dBm, satisfaction 98, on Hall`, or `Home, on a cable`, or `Home, off the network for 4 minutes` while a phone that has just dropped off Wi-Fi is still counted as home, or `Away, off the network for 25 minutes`. With a geofence switch keeping a phone home it reads `Home by the geofence, ...`, and a blocked device's summary starts `Blocked on the controller.`

| Shown as | What it means |
|---|---|
| **Summary** | The line the device list shows, described above. |
| **Presence (home/away)** | **home** or **away**. It turns to home the moment the device connects, and to away only after it has been off your network for the **Presence: away after (minutes)** setting — ten minutes to start with — because phones drop off Wi-Fi for short spells all day. With a geofence switch paired, away can come much sooner, as [How it works](how-it-works.md) explains. |
| **Presence Changed At** | When it last changed between home and away, such as `14:05 27-Sep`. |
| **Presence Source** | What decided it: **wifi**, **geofence**, or **wifi+geofence** when both agree the device is home. |
| **Minutes Since Seen** | How long since the device was last connected. 0 while it is connected. |
| **Seconds Offline** | The same in seconds. |
| **Last Seen (epoch)** | When the device was last seen, as a count of seconds, for scripts. |
| **Signal (dBm)** | Its signal strength. A device on a cable has none, so this keeps its last value rather than reading 0. |
| **Satisfaction** | Its satisfaction score. Left as it was, rather than set to 0, when the controller sends none. |
| **Connected AP** | The access point it is using. |
| **SSID** | The name of the Wi-Fi network it is on. |
| **Channel** | The channel it is using. |
| **Wired** | Ticked if it is connected by cable. |
| **Vendor (MAC OUI)** | The maker, as worked out from its hardware address. |
| **Blocked on the Controller** | New in 0.12.0. Ticked when the controller's records say the device is blocked from the network, and unticked when they say it is not. It is read every five minutes and straight after a **Block Client** or **Unblock Client** action, only while a WiFi Client device exists. When the records say nothing about the device, or have not been read yet, it keeps its last reading, so check **Blocked State Known** before trusting it. |
| **IP Address** and **Hostname** | New in 0.14.0. Its address on your network, and the name it gives itself. |
| **Connected Since** and **Connected For (s)** | New in 0.14.0. When it last connected, and for how long. |
| **Receive Rate (kb/s)** and **Transmit Rate (kb/s)** | New in 0.14.0. The Wi-Fi speeds it is using now. A device on a cable has none. |
| **Wired Link Speed (Mbps)**, **Switch (wired)** and **Switch Port (wired)** | New in 0.14.0. For a device on a cable, its link speed and the switch and port it is plugged into. |
| **Blocked State Known** | Ticked when the controller's records said, at the last check, whether the device is blocked. Unticked means **Blocked on the Controller** is an old reading, or was never read. |

While the device is away, the signal, satisfaction and access point states keep the values they had when it was last seen. The 0.14.0 states are built from the documents, not yet proven on a real network: their field names come from client rows recorded in aiounifi's tests.

To make a device for every client at once, use **Create Devices for All Clients...** on the [plugin menu](plugin-menu.md).

## Geofence Switch

A plain on and off switch with nothing to set up. On means the phone is inside your home area. It does nothing by itself — its only job is to be switched by the phone's own location, through Apple Home, and read by a UniFi WiFi Client device. [How it works](how-it-works.md) explains how to set one up. Make one for each phone you follow.
