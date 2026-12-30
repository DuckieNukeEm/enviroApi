# Security

## In short

- **Create an API key.** Without one, anyone who can connect can delete your saved readings.
- **Allow as few devices as possible**, with the [network](options.md#network) setting.
- **Never make enviroApi reachable from the internet**, such as by forwarding a port on your router.
- If you don't trust everyone on your network, use [HTTPS](#https) or a [VPN](#how-to-be-safer) too.

## Without an API key

Any device in your allowed network can use everything. That includes guests, smart TVs, and any device that's been hacked. They can:

- **Permanently delete all of your saved readings.** Deleting takes two requests and a code, but that only prevents accidents. Anyone who asks gets a code.
- **Read every sensor and your saved readings.** Changes in light, noise and air quality can show when someone is home, awake or away.
- **Turn the gas heater on or off.** The heater uses power, and warms the board, which affects other readings.
- **Turn the microphone on or off**, if you allowed it. They can see how loud it is, but can't listen: sound never leaves the Pi.
- **Slow it down for everyone**, by asking for readings constantly.

**Websites can do some of this too.** A page open in a browser on your network may be able to send commands to the Pi, such as turning on the heater, without you noticing. A key prevents this, because the website doesn't know it.

If only the Pi itself can connect (`127.0.0.1`), the same applies to every program and user on the Pi.

## What a key protects

| Address | Needs the key |
|---|---|
| `/sensors`, `/readings`, `/climate` and every sensor | Yes |
| `/history`, including deleting it | Yes |
| `/gas` and `/noise`, including turning them on and off | Yes |
| `/` | No. It only shows that enviroApi is running |
| `/docs`, `/redoc`, `/openapi.json` | No. They describe the API, and contain no readings |

To create a key, run `./setup.sh configure`. It's shown only once.

## What can still go wrong with a key

**It can be copied from your network.** Without HTTPS or a VPN, the key and the readings are sent as plain text. Someone able to watch your network traffic can read both, then use the key.

**There's only one key, and it can do everything.** Anyone you give it to can also delete your saved readings. There's no read-only key, and no record of who did what.

**Your copy can leak.** Keep it in a password manager, not in a shared file, a screenshot or a program you publish.

**Someone with access to the Pi doesn't need it.** Only the key's fingerprint is stored, so the key can't be read from the Pi, its SD card or a backup. But root, or anyone holding the SD card, can open the saved readings directly, or replace the fingerprint with their own.

**Wrong keys aren't blocked.** Someone can keep guessing. The keys that setup creates are far too long to guess. A short one that you choose yourself with `ENVIROAPI_API_KEY` may not be.

**`/docs` and `/redoc` load part of their page from another website.** If you type your key into `/docs`, you're trusting that website too. Use `curl` or a program to avoid it.

**A key doesn't stop someone from overloading the Pi** with requests. Even refused requests take some work.

## HTTPS

[HTTPS](options.md#https) encrypts everything between your device and the Pi, using a certificate that you provide.

| It protects against | It doesn't protect against |
|---|---|
| Someone on your network copying the key or the readings | Anyone using the API, if there's no key |
| Another device pretending to be your Pi | A key that leaked some other way |

This relies on your devices trusting the certificate. **If you click past a browser's warning, you can't be sure you're talking to your Pi**, so don't enter your key.

Keep the certificate's private key private. Anyone who has it can pretend to be your Pi.

## What the network setting does

It checks the address each request comes from, and refuses the rest. It's a useful extra, but it isn't a password:

- It allows devices, not people. Everyone using an allowed device can connect.
- Addresses can change hands. Your router may give one to a different device later.
- **A proxy on the Pi switches it off.** If requests go through another program on the Pi, such as nginx, they all seem to come from the Pi itself, which is always allowed. Restrict access in that program instead.

## How to be safer

1. **Create a key**, with `./setup.sh configure`.
2. **Allow one device** instead of the whole network, if only one needs it. Give it a fixed address in your router's settings.
3. **Encrypt the traffic**, with [HTTPS](options.md#https) or a VPN such as WireGuard or Tailscale. A VPN is a private, encrypted network between your own devices, and is also the safer way to connect from away. Set `network` to the VPN's range, so that nothing else can connect.
4. **[Back up your saved readings](install.md#back-up-your-saved-readings)**, and keep the copy private. It's the only way to get them back if they're deleted.
5. **Don't allow the microphone** if you don't use it. Then nobody can turn it on through the API.
6. **Keep the Pi up to date**, with `sudo apt update && sudo apt full-upgrade`.

## If your key leaks

Run `./setup.sh configure`, answer `n` to keeping your current key, and create a new one. The old one stops working when enviroApi restarts, which setup does for you. Then update the devices and programs that use it.
