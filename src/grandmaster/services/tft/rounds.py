"""云顶每个回合自己的金币、等级、血量：从一次次读到的数字推出每个回合记什么。只有规则，不碰 Qt 和屏幕。

数字一直在变，也会偶尔读错，所以连着两次读到一样的才算数，变得不合常理的要多看几次。
回合号正在变的时候先不记：发下来的钱要算在新的回合里。
"""

from __future__ import annotations

from dataclasses import dataclass

from grandmaster.data.tft.journal import Round, Track, stage_order

SURE = 2  # 连着读到几次一样的才算数
DOUBT = 5  # 回合往回走、等级变低这种，多半是读错了，要看这么多次
GONE_S = 20.0  # 这么久没看到，就当打完了
SAME_GAME_S = 900.0  # 隔了这么久再看到，当成另一局


class _Steady:
    """连着几次读到一样的才认。没读出来的不算，也不打断。"""

    def __init__(self) -> None:
        self.value: int | str | None = None
        self.close = False  # 刚变，再看到一次就算数
        self._next: int | str | None = None
        self._times = 0

    def see(self, value: int | str | None, need: int = SURE) -> bool:
        """这个数现在算不算数。"""
        self.close = False
        if value is None:
            return False
        if value != self.value:
            self._times = self._times + 1 if value == self._next else 1
            self._next = value
            if self._times < need:
                self.close = need == SURE
                return False
            self.value = value
        self._next, self._times = None, 0
        return True


@dataclass
class _Notes:
    gold: int | None = None
    peak: int | None = None
    level: int | None = None
    hp: int | None = None

    def as_round(self, stage: str) -> Round:
        return Round(stage, self.gold, self.peak, self.level, self.hp)


def _follows(before: str, stage: str) -> bool:
    """stage 是不是 before 的下一个回合。每个阶段几个回合不一定，第一阶段更短。"""
    (a, b), (c, d) = stage_order(before), stage_order(stage)
    return (c, d) == (a, b + 1) or (c, d) == (a + 1, 1) and b >= 3


class RoundLog:
    def __init__(self) -> None:
        self._begin()

    def _begin(self) -> None:
        self._at = self._end = self._last = 0.0
        self._rounds: dict[str, _Notes] = {}
        self._stage, self._gold, self._level, self._hp = (_Steady() for _ in range(4))
        self._out = False  # 自己已经出局：留下来看别人打时，屏幕上的数字不是自己的
        self._told = True  # 最新的已经交出去存了

    @property
    def unsure(self) -> bool:
        """有数字刚变、还没确认：早点再看一眼。连着花钱时一个数只停留不到半秒，慢了就漏掉。"""
        return any(s.close for s in (self._stage, self._gold, self._level, self._hp))

    @property
    def current(self) -> tuple[float, Round] | None:
        """这一局什么时候开始的、最新一个回合认准了的数字。自己出局以后停在出局的那个回合。"""
        if not self._rounds:
            return None
        stage, notes = next(reversed(self._rounds.items()))
        return self._at, notes.as_round(stage)

    def see(self, stage: str, gold: int | None, level: int | None, hp: int | None, now: float) -> Track | None:
        """看到了一次。一个回合记完、自己出局或者开了新的一局时，返回要存的那一局。"""
        done = None
        if self._last and now - self._last > SAME_GAME_S:
            done = self._finish()
            self._begin()
        before = self._stage.value
        if not stage or not self._stage.see(stage, SURE if before and _follows(before, stage) else DOUBT):
            return done
        self._last = now
        if stage != before:
            if before:
                done = self._finish()
                if stage_order(stage) < stage_order(before):
                    self._begin()
                    self._stage.see(stage, 1)
                    self._last = now
            if not self._out:
                self._rounds[stage] = _Notes()
                self._at = self._at or now
        if self._out:
            return done
        self._end, self._told = now, False
        self._note(self._rounds[stage], gold, level, hp)
        if self._hp.value == 0:
            self._out = True
            return self._finish()
        return done

    def _note(self, r: _Notes, gold: int | None, level: int | None, hp: int | None) -> None:
        if self._gold.see(gold):
            r.gold, r.peak = gold, max(gold, r.peak or 0)
        was = self._level.value
        if self._level.see(level, SURE if level and (was is None or was <= level <= was + 2) else DOUBT):
            r.level = level
        was = self._hp.value
        if self._hp.see(hp, SURE if hp and (was is None or was - 60 <= hp <= was) else DOUBT):
            r.hp = hp

    def miss(self, now: float) -> Track | None:
        """没看到。确定看不到了的那一下返回这一局。"""
        for s in (self._stage, self._gold, self._level, self._hp):
            s.close = False
        return self._finish() if now - self._end >= GONE_S else None

    def _finish(self) -> Track | None:
        """到现在为止的这一局。和上次交出去的一样就不用再存。"""
        if self._told:
            return None
        self._told = True
        rounds = tuple(n.as_round(s) for s, n in self._rounds.items() if n != _Notes())
        return Track(self._at, self._end, rounds) if rounds else None
