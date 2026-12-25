# play: {"players": 1, "mode": "listen", "timeout": 40, "args": {}}
# the flight recorder must know what he holds. Fails on purpose, so that the recording is kept.
def test(t):
    yield t.wait(1); t.give('/Game/BrickRigs/Items/FireExtinguisher/BP_FireExtinguisher.BP_FireExtinguisher_C'); yield t.wait(2); t.check("fails on purpose", False)
