import warnings

class BaseNode:
    def __init__(self): self.params, self.successors = {}, {}
    def set_params(self, params): self.params = params
    def next(self, node, action = 'default'):
        if action in self.successors: warnings.warn(f"Overwriting successor for action '{action}'")
        self.successors[action]=node; return node
    def prep(self, shared): pass
    def exec(self, prep_res): pass
    def post(self, shared, prep_res, exec_res): pass 
    def _exec(self, prep_res): return self.exec(prep_res)
    def _run(self, shared): p = self.prep(shared); e = self._exec(p); return self.post(shared, p, e)
    def run(self, shared):
        if self.successors: warnings.warn("Node won't run successors. Use Flow.")
        return self._run(shared)
    def __rshift__(self, other): return self.next(other)
    def __sub__(self, action):
        if isinstance(action, str): return _ConditionalTransition(self, action)
        raise TypeError("Action must be a string")

class _ConditionalTransition:
    def __init__(self, src, action): self.src, self.action = src, action
    def __rshift__(self, tgt): return self.src.next(tgt, self.action)

# class Node(BaseNode):
#     def __init__(self, )
