# ProNet live rooms: our own WebRTC (no Jitsi, no third-party video service)

## How it works
- Camera/microphone/screen go **directly between browsers** (WebRTC). Django only carries the small signalling messages (offer, answer, ICE), the room chat and the roster, using short polling (Vercel has no WebSockets).
- The host and approved **speakers** send audio/video. Everyone else watches; a viewer taps "Ask to speak" and the host taps "Let speak".
- Host can remove a person, share the screen, mute mic / camera. Viewers see the host and speakers; chat is for everybody.
- Limits (env vars): `LIVE_MAX_PARTICIPANTS` (default 8 people in a room), `LIVE_MAX_SPEAKERS` (default 4 including the host). Video is capped at about 640x360 / 700 kbps so a normal home upload can feed several viewers.

## Honest limits
- Without a media server (SFU) every sender uploads one copy per viewer, so this is for **small and medium rooms** (classes, Q&A, interviews, small webinars), not thousands of viewers. For a big audience run an SFU (LiveKit / mediasoup) on your own VPS later; the room page and roster can stay.
- On some networks (mobile data, offices, strict NAT) a direct connection is impossible. A **TURN relay** fixes that. Without TURN expect roughly 1 in 6 people not to connect.
- Browsers need **https** for camera access (your Vercel domain is fine; `localhost` also works).

## STUN / TURN (your own server)
`LIVE_STUN_URLS` defaults to Google's public STUN (it only tells a browser its public address, no media goes through it). To use only your own server, set `LIVE_STUN_URLS=stun:turn.yourdomain.com:3478`.

### Install coturn on an Ubuntu VPS (about 10 minutes)
```
sudo apt update && sudo apt install -y coturn
sudo sed -i 's/#TURNSERVER_ENABLED=1/TURNSERVER_ENABLED=1/' /etc/default/coturn
```
`/etc/turnserver.conf`:
```
listening-port=3478
tls-listening-port=5349
fingerprint
use-auth-secret
static-auth-secret=PUT_A_LONG_RANDOM_SECRET_HERE
realm=turn.yourdomain.com
total-quota=100
no-multicast-peers
no-cli
# after you get a certificate (certbot) add:
# cert=/etc/letsencrypt/live/turn.yourdomain.com/fullchain.pem
# pkey=/etc/letsencrypt/live/turn.yourdomain.com/privkey.pem
```
```
sudo systemctl enable --now coturn
```
Open firewall ports: 3478 (TCP+UDP), 5349 (TCP), and UDP 49152-65535 (relay range).

### Vercel environment variables (then Redeploy)
| Name | Value |
|---|---|
| `LIVE_TURN_URLS` | `turn:turn.yourdomain.com:3478,turns:turn.yourdomain.com:5349` |
| `LIVE_TURN_SECRET` | the same secret as `static-auth-secret` |
| `LIVE_STUN_URLS` | optional, `stun:turn.yourdomain.com:3478` |
| `LIVE_MAX_PARTICIPANTS` / `LIVE_MAX_SPEAKERS` | optional |

ProNet makes a short-lived (6 hour) TURN login for each person from the secret, so no permanent password is ever sent to browsers.

## Database
Run `NEON_UPDATE_phase34_live_webrtc.sql` once in the Neon SQL editor (it is safe to run twice).
