"""Scroll state machine: voice lock, fallback drift and rewind suppression."""


class ScrollController:
    def __init__(self, follow_speed: float, fallback_speed: float, grace: float = 0.8):
        self.follow_speed = follow_speed
        self.fallback_speed = fallback_speed
        self.grace = grace
        self.view_y = 0.0
        self.locked = False
        self.since_heard = 0.0
        self.suppress_remaining = 0.0
        self.mic_off_flag = False

    def update(self, dt: float, target_y: float | None, paused: bool) -> float:
        if paused:
            return self.view_y
        if self.suppress_remaining > 0:
            self.suppress_remaining -= dt
            self.since_heard = 0.0
            return self.view_y
        if target_y is not None:
            self.locked = True
            self.since_heard = 0.0
            step = (target_y - self.view_y) * min(1.0, dt * self.follow_speed / 600.0)
            self.view_y += step
        else:
            previous = self.since_heard
            self.since_heard += dt
            previous_over = max(0.0, previous - self.grace)
            over = max(0.0, self.since_heard - self.grace)
            self.view_y += self.fallback_speed * (over - previous_over)
            if self.since_heard > self.grace:
                self.locked = False
        return self.view_y

    def rewind(self) -> None:
        self.view_y = 0.0
        self.locked = False
        self.since_heard = 0.0
        self.suppress_remaining = 2.0

    def mic_off(self, off: bool) -> None:
        self.mic_off_flag = off
        self.since_heard = 0.0
        if off:
            self.locked = False

    def lock_on(self, index: int) -> None:
        self.locked = True
        self.since_heard = 0.0
