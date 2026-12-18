"""`ghostcash buffer-queue` - what is waiting in Buffer's queue, per channel.

Read-only. It asks Buffer how many posts are scheduled on each channel and
when the first and last of them go out, so the numbers can be compared with
Buffer's own calendar. It is also the quickest way to confirm that Buffer
answers the "what is scheduled?" question the way GhostCash expects before
videos are queued automatically (human_approval_mode.publishing:
AUTONOMOUS - see publishing/buffer_queue.py).

It needs only BUFFER_API_KEY (no database), so it can be run on any
machine that has the key in its .env.
"""

from __future__ import annotations

import argparse
from datetime import datetime

from ghostcash.config.loader import ConfigError, load_config, validate_environment
from ghostcash.publishing.base import PublisherError
from ghostcash.publishing.buffer import SERVICE_TO_PLATFORM, BufferPublisher
from ghostcash.publishing.buffer_queue import read_channel_queues
from ghostcash.publishing.channels import resolve_organization_id
from ghostcash.publishing.factory import get_publisher


def _format_due(value: str) -> str:
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return moment.strftime("%Y-%m-%d %H:%M UTC")


def run(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config_path)
    except ConfigError as exc:
        print(f"[error] {exc}")
        return 1

    missing = validate_environment(["publishing"], config)
    if missing:
        print(f"[error] missing required environment variable(s): {', '.join(missing)}")
        return 1

    try:
        publisher = get_publisher(config)
        if not isinstance(publisher, BufferPublisher):
            print("[error] this command is Buffer-specific.")
            return 1
        organization_id = resolve_organization_id(publisher, config)
        channels = [
            channel
            for channel in publisher.get_channels(organization_id)
            if str(channel.get("service", "")).lower() in SERVICE_TO_PLATFORM
        ]
        queues = read_channel_queues(
            publisher, organization_id, [str(channel["id"]) for channel in channels]
        )
    except PublisherError as exc:
        print(f"[error] {exc}")
        return 1

    limit = config.publishing.max_scheduled_per_channel
    autonomous = config.human_approval_mode.publishing.strip().upper() == "AUTONOMOUS"
    print("Buffer queue (posts waiting for their time slot)")
    print("=" * 48)
    if not channels:
        print("No YouTube, Instagram or TikTok channels are connected to this Buffer account.")
    for channel in channels:
        queue = queues[str(channel["id"])]
        name = channel.get("displayName") or channel.get("name") or channel["id"]
        limit_text = f" of {limit}" if limit > 0 else ""
        print(f"{name} ({channel.get('service')}): {queue.waiting}{limit_text} waiting")
        if queue.due_times:
            print(f"    first goes out: {_format_due(queue.due_times[0])}")
            print(f"    last goes out:  {_format_due(queue.due_times[-1])}")

    print()
    _print_health(publisher, organization_id, channels)

    print()
    if publisher.scheduled_status:
        print(f"Buffer's name for a queued post: '{publisher.scheduled_status}'.")
    print(
        "New videos are sent to Buffer "
        + (
            "straight into the queue (human_approval_mode.publishing is AUTONOMOUS)."
            if autonomous
            else "as DRAFTS that you queue by hand (human_approval_mode.publishing is "
            "APPROVAL_REQUIRED)."
        )
    )
    print("Compare the counts above with Buffer's calendar before relying on them.")
    return 0


ERROR_POSTS_SHOWN = 5


def _print_health(
    publisher: BufferPublisher, organization_id: str, channels: list[dict]
) -> None:
    """Buffer health: is each channel connected, and did any post fail?

    Read-only: two extra queries (failed posts, drafts) per account."""
    names = {
        str(c["id"]): str(c.get("displayName") or c.get("name") or c["id"]) for c in channels
    }
    print("Buffer health")
    print("=" * 48)
    for channel in channels:
        problems = [
            label
            for key, label in (
                ("isDisconnected", "DISCONNECTED - reconnect it in Buffer"),
                ("isLocked", "LOCKED - check the plan or channel in Buffer"),
                ("isQueuePaused", "queue PAUSED in Buffer"),
            )
            if channel.get(key)
        ]
        state = "; ".join(problems) if problems else "connected"
        print(f"{names[str(channel['id'])]} ({channel.get('service')}): {state}")

    ids = list(names)
    for status, title in (("error", "Failed posts"), ("draft", "Drafts")):
        try:
            posts = publisher.get_posts_with_status(organization_id, status, ids)
        except PublisherError as exc:
            print(f"{title}: could not read ({exc})")
            continue
        print(f"{title}: {len(posts)}")
        if status != "error":
            for name in sorted({names.get(str(p.get("channelId")), "?") for p in posts}):
                count = sum(1 for p in posts if names.get(str(p.get("channelId"))) == name)
                print(f"    {name}: {count}")
            continue
        reasons: dict[str, int] = {}
        for post in posts:
            error = post.get("error") or {}
            reason = " ".join(str(error.get("message") or "no reason given").split())
            label = f"{names.get(str(post.get('channelId')), '?')}: {reason}"
            reasons[label] = reasons.get(label, 0) + 1
        for label, count in sorted(reasons.items(), key=lambda item: -item[1]):
            print(f"    {count} x {label}")
        newest = sorted(posts, key=lambda p: str(p.get("dueAt") or ""), reverse=True)
        for post in newest[:ERROR_POSTS_SHOWN]:
            text = " ".join(str(post.get("text") or "").split())[:60]
            due = _format_due(str(post.get("dueAt") or "")) if post.get("dueAt") else "no time"
            print(f"    {due}  {names.get(str(post.get('channelId')), '?')}: {text}")
