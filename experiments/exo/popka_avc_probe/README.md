# PopkaDisplay local AVC probe (REVIEW)

Issue #5040 / #5044. This is a local decoder experiment, **not a remote display client or Windows sender**.
Upstream MIT: https://github.com/PopaSpinka/PopkaDisplay, pinned commit
dc1fbff77af0657bd57be6c74d4f7ff1d0f69568. Original license retained. VideoDecoder and TestPlayer
are the adapted upstream components. LocalProbeActivity is the new isolated test UI.

API 25+, H.264 Annex-B, 1280x800, 30 fps pacing, 90 synthetic access units. No permissions,
HOME role, USB accessory, device admin, network session, signing or install logic.
Hardware codec selection/rendering must be verified on the actual device; compilation,
splitter tests and static REA inspection do not establish physical display performance.

Use existing JDK 17, Android platform 34 / build-tools 34.0.0 and Python 3.11+.
Generate the synthetic input with FFmpeg (encoder builds can change the digest):

    ffmpeg -f lavfi -i testsrc2=size=1280x800:rate=30 -frames:v 90 -an -c:v libx264 -threads 2 -preset ultrafast -tune zerolatency -profile:v baseline -pix_fmt yuv420p -x264-params keyint=30:min-keyint=30:scenecut=0:bframes=0:aud=1:repeat-headers=1 -f h264 sample.h264

Calculate SHA-256 of your generated file. Run:

    python3 -m unittest -v test_build_unsigned
    python3 build_unsigned.py --sample sample.h264 --sample-sha256 SHA256 --output /path/to/new/output --android-sdk /path/to/sdk --java-home /path/to/jdk17

The output directory must not already exist. No binary or private signing material is checked in.
The initial verified sample hash is b47a9f2e8d9914985cf63f5bd3821bc293f41a56805b9101383a4420bc548a0e.
Initial unsigned local prototype SHA-256 f450030e85ea539a854c65ae4646a28b04a69817f0121d1a2b64144eadfa9f7d.
REA 6.8.0 package inspection, resource decoding, class inventory and signature inspection passed
on that exact artifact. Its signature is absent. Any changed/rebuilt artifact needs a new review.
The current full Skeleton test gate has five known independently reproduced baseline failures
(#5039). No production files or tests are modified here. Signing, device installation, actual
hardware decode, Windows sender and network pairing require separate reviewed steps.
