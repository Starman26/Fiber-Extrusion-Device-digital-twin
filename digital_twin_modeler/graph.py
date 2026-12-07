"""TwinGraph: declare a digital twin as nodes wired by signal name, then compile it.

    graph = TwinGraph("motor rig")
    graph.add_input("t", "voltage")
    graph.add_node("controller", SpeedController())
    graph.add_node("motor", Motor())
    graph.add_node("encoder", Encoder())
    graph.add_feedback("measured_rpm", initial=0.0)
    graph.observe("measured_rpm", corrects="motor.rpm", learns="K", poles=(-4.0, -0.1), needs="voltage")
    twin = graph.compile()
    signals = twin.step({"t": 0.0, "voltage": 12.0}, dt=0.01)
    twin.correct({"measured_rpm": 31.2}, dt=0.1, t=0.1)

A node is anything with INPUTS, OUTPUTS and step(u, dt) -> dict (a Block, a controller). Nodes run in the order they
were added. An output feeds every later node that lists it as input; there are no explicit edges. A node that reads a
signal produced later in the step gets the value of the previous step, and that signal must be declared with
add_feedback.

observe(output, corrects="block.state", learns="block.param" or "param", poles=(state, parameter), ...) declares in
one line how a real measurement corrects the twin: a ParameterObserver on that block (add_observer takes any Observer
instance, e.g. a custom one). needs="actuator signal" says the parameter is only identifiable while the twin runs that
actuator on the real command. The same declaration fits twin.json under "observers" (digital_twin_modeler/project.py).
"""


import difflib

__all__ = ["CompiledGraph", "GraphError", "TwinGraph"]


def split_reference(reference: str, what: str) -> tuple:
    """"block.attribute" -> (block, attribute)."""
    if not isinstance(reference, str) or reference.count(".") != 1 or not all(reference.split(".")):
        raise GraphError(f'{what} must look like "block.name", got {reference!r}')
    block, attribute = reference.split(".")
    return block, attribute


def parameter_observer(output: str, corrects: str, learns: str, poles, needs=None, **options):
    """The ParameterObserver that observe() declares. learns: "block.param", or "param" of the corrected block."""
    from digital_twin_modeler.observers import ParameterObserver

    block, state = split_reference(corrects, "corrects")
    if isinstance(learns, str) and "." not in learns and learns:
        learns = f"{block}.{learns}"
    param_block, param = split_reference(learns, "learns")
    if param_block != block:
        raise GraphError(f"learns {learns!r} names another block than corrects {corrects!r}: one observer, one block")
    if not isinstance(output, str) or not output:
        raise GraphError(f"output must be the twin signal the measurement is compared with, got {output!r}")
    try:
        return ParameterObserver(block=block, state=state, param=param, output=output, poles=tuple(poles), needs=needs, **options)
    except TypeError as e:
        raise GraphError(f"observe({output!r}, corrects={corrects!r}): {e}") from e
    except ValueError as e:
        raise GraphError(f"observe({output!r}, corrects={corrects!r}): {e}") from e


class GraphError(ValueError):
    """A twin graph that cannot run as declared."""


def _close(name, known) -> str:
    match = difflib.get_close_matches(name, list(known), n=1, cutoff=0.6)
    return f"; did you mean '{match[0]}'?" if match else ""


class TwinGraph:
    def __init__(self, name: str = "twin"):
        self.name = name
        self.inputs: list[str] = []
        self.nodes: dict = {}
        self.feedback: dict[str, float] = {}
        self.observers: dict = {}

    def add_input(self, *signals: str) -> "TwinGraph":
        """External signals passed to step() (time, operator inputs)."""
        for signal in signals:
            if signal not in self.inputs:
                self.inputs.append(signal)
        return self

    def add_node(self, name: str, node) -> "TwinGraph":
        if name in self.nodes:
            raise GraphError(f"duplicate node '{name}'")
        for attr in ("INPUTS", "OUTPUTS", "step"):
            if not hasattr(node, attr):
                raise GraphError(f"node '{name}' has no {attr}")
        self.nodes[name] = node
        return self

    def add_feedback(self, signal: str, initial: float = 0.0) -> "TwinGraph":
        """Signal read one step late by the nodes that run before its producer."""
        self.feedback[signal] = initial
        return self

    def add_observer(self, name: str, observer) -> "TwinGraph":
        """Observer run by CompiledGraph.correct() with measurements of the real system."""
        if name in self.observers:
            raise GraphError(f"duplicate observer '{name}' (observe(..., name=...) gives it another name)")
        self.observers[name] = observer
        return self

    def observe(self, output: str, corrects: str, learns: str, poles, name: str | None = None, needs: str | None = None,
                **options) -> "TwinGraph":
        """A real measurement of `output` corrects the state `corrects` ("block.state") and learns the parameter
        `learns` ("block.param" or "param") of that block: a ParameterObserver named after the block (or `name`).
        poles: (state pole, parameter pole) [1/s]; options: bounds, min_sensitivity, settle_s, valid, filter_s."""
        observer = parameter_observer(output, corrects, learns, poles, needs=needs, **options)
        return self.add_observer(name or observer.block, observer)

    def compile(self) -> "CompiledGraph":
        return CompiledGraph(self)


class CompiledGraph:
    """Validated, runnable twin graph.

    nodes: every node by name. blocks: same dict (faults and observers address blocks by name).
    edges: (source node or "input", destination node, signal, late) inferred from the signal names.
    signals: values of the last step. memory: feedback values carried to the next step.
    """

    def __init__(self, graph: TwinGraph):
        self.name = graph.name
        self.inputs = tuple(graph.inputs)
        self.nodes = dict(graph.nodes)
        self.blocks = self.nodes
        self.observers = {}
        self.memory = dict(graph.feedback)
        self._initial_memory = dict(graph.feedback)
        self.signals: dict = {}
        self.dt = None
        self.producer = {}
        for name, node in self.nodes.items():
            for signal in node.OUTPUTS:
                if signal in self.producer or signal in self.inputs:
                    raise GraphError(f"signal '{signal}' of node '{name}' is already produced by "
                                     f"'{self.producer.get(signal, 'input')}'")
                self.producer[signal] = name
        for signal in self.memory:
            if signal not in self.producer:
                raise GraphError(f"feedback signal '{signal}' is not produced by any node{_close(signal, self.producer)}")
        self.edges = []
        self._plan = []
        available = set(self.inputs)
        for name, node in self.nodes.items():
            reads = []
            for signal in node.INPUTS:
                late = signal not in available
                if late and signal not in self.memory:
                    if signal in self.producer:
                        hint = (f"it is produced later by '{self.producer[signal]}': declare it with "
                                f"add_feedback('{signal}') to read the value of the previous step")
                    else:
                        hint = f"no node or input provides it{_close(signal, list(self.producer) + list(self.inputs))}"
                    raise GraphError(f"node '{name}' reads '{signal}' before it exists: {hint}")
                reads.append((signal, late))
                self.edges.append((self.producer.get(signal, "input"), name, signal, late))
            self._plan.append((node, tuple(reads)))
            available.update(node.OUTPUTS)
        for name, observer in graph.observers.items():
            self.set_observer(name, observer)

    def set_observer(self, name: str, observer) -> None:
        """Adds the observer, or replaces the one of that name; bound to this graph at once."""
        try:
            observer.bind(self)
        except KeyError as e:
            raise GraphError(f"observer '{name}': {e.args[0] if e.args else e}") from e
        self.observers[name] = observer

    def observe(self, output: str, corrects: str, learns: str, poles, name: str | None = None, needs: str | None = None,
                **options) -> "CompiledGraph":
        """Same as TwinGraph.observe on a compiled graph: the observer is bound now (replaces one of the same name)."""
        observer = parameter_observer(output, corrects, learns, poles, needs=needs, **options)
        self.set_observer(name or observer.block, observer)
        return self

    def set_feedback(self, **values: float) -> None:
        for signal, value in values.items():
            if signal not in self.memory:
                raise GraphError(f"'{signal}' is not a feedback signal{_close(signal, self.memory)}")
            self.memory[signal] = value

    def reset(self) -> None:
        for node in self.nodes.values():
            if hasattr(node, "reset"):
                node.reset()
        self.memory = dict(self._initial_memory)
        self.signals = {}

    def step(self, inputs: dict, dt: float) -> dict:
        """Advance every node once. Returns all signals of this step."""
        signals = dict(inputs)
        memory = self.memory
        for node, reads in self._plan:
            signals.update(node.step({k: (memory[k] if late else signals[k]) for k, late in reads}, dt))
        for k in memory:
            memory[k] = signals[k]
        self.signals, self.dt = signals, dt
        return signals

    def correct(self, measurements: dict, dt: float, t: float | None = None, only=None) -> None:
        """Run the observers. measurements: real values keyed by the twin signal they measure; dt: time since the
        last correction [s]. only: observer names to run (default all)."""
        for name, observer in self.observers.items():
            if only is None or name in only:
                observer.update(self, measurements.get(observer.output), dt, t)

    def describe(self) -> dict:
        return {"name": self.name, "inputs": list(self.inputs),
                "nodes": [{"name": name, "type": type(node).__name__, "inputs": list(node.INPUTS),
                           "outputs": list(node.OUTPUTS)} for name, node in self.nodes.items()],
                "edges": [{"from": a, "to": b, "signal": s, "late": late} for a, b, s, late in self.edges],
                "feedback": list(self.memory),
                "observers": [{"name": name, "type": type(o).__name__, **o.describe()}
                              for name, o in self.observers.items()]}
