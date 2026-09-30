"""Block: the common interface of every component. Signals in, signals out; params, health and state inside."""


class Block:
    INPUTS: tuple[str, ...] = ()
    OUTPUTS: tuple[str, ...] = ()
    HEALTH_RANGE: dict[str, tuple] = {}

    def __init__(self, **overrides):
        self.params = self.default_params()
        self.health = self.default_health()
        for key, value in overrides.items():
            target = self.params if key in self.params else self.health
            if key not in target:
                raise KeyError(f"{type(self).__name__} has no param or health '{key}'")
            target[key] = value
        self.state = self.initial_state()

    def default_params(self) -> dict:
        return {}

    def default_health(self) -> dict:
        return {}

    def initial_state(self) -> dict:
        return {}

    def step(self, u: dict, dt: float) -> dict:
        raise NotImplementedError

    def reset(self) -> None:
        self.state = self.initial_state()
