import warnings, time, copy  # 导入标准库：warnings 发出警告，time 用于等待，copy 用于拷贝对象

class BaseNode:  # 所有节点的基类，定义节点的通用接口
    def __init__(self): self.params, self.successors = {}, {}  # 初始化：params 存节点参数，successors 存后继节点（action -> node 的字典映射）
    def set_params(self, params): self.params = params  # 设置节点参数
    def next(self, node, action = 'default'):  # 注册后继节点，action 是触发跳转的动作名，默认为 'default'
        if action in self.successors: warnings.warn(f"Overwriting successor for action '{action}'")  # 若该 action 已有后继节点，发出覆盖警告
        self.successors[action]=node; return node  # 记录后继节点，并返回该节点（方便链式调用）
    def prep(self, shared): pass  # 预处理钩子：从 shared store 读取数据，子类可覆盖，返回值传给 exec
    def exec(self, prep_res): pass  # 执行钩子：核心计算逻辑（如 LLM 调用），子类可覆盖，返回值传给 post
    def post(self, shared, prep_res, exec_res): pass  # 后处理钩子：将结果写回 shared store，返回值为下一个 action 字符串
    def _exec(self, prep_res): return self.exec(prep_res)  # 内部执行方法，直接调用 exec（子类 Node 会重写此方法加入重试逻辑）
    def _run(self, shared): p = self.prep(shared); e = self._exec(p); return self.post(shared, p, e)  # 内部运行：依次调用 prep -> _exec -> post，返回 post 的结果（即下一个 action）
    def run(self, shared):  # 对外暴露的运行方法，用于单独测试节点
        if self.successors: warnings.warn("Node won't run successors. Use Flow.")  # 若注册了后继节点却直接 run，提示应使用 Flow
        return self._run(shared)  # 执行节点逻辑
    def __rshift__(self, other): return self.next(other)  # 重载 >> 运算符：node_a >> node_b 等价于 node_a.next(node_b)
    def __sub__(self, action):  # 重载 - 运算符：node_a - "action" 返回一个条件跳转的中间对象
        if isinstance(action, str): return _ConditionalTransition(self, action)  # action 必须是字符串，返回 _ConditionalTransition 等待后续 >> 完成连接
        raise TypeError("Action must be a string")  # 不是字符串则抛出类型错误

class _ConditionalTransition:  # 内部辅助类，表示"某节点 + 某 action"的待连接状态（不直接使用）
    def __init__(self, src, action): self.src, self.action = src, action  # 保存源节点和 action 名称
    def __rshift__(self, tgt): return self.src.next(tgt, self.action)  # 重载 >>：完成 node_a - "action" >> node_b 的连接

class Node(BaseNode):  # 带重试功能的节点，继承 BaseNode
    def __init__(self, max_retries = 1, wait = 0): super().__init__(); self.max_retries, self.wait = max_retries, wait  # max_retries：最大尝试次数（含第一次），wait：每次重试前等待的秒数
    def exec_fallback(self, prep_res, exc): raise exc  # 所有重试失败后的兜底处理，默认重新抛出异常，子类可覆盖以返回默认值
    def _exec(self, prep_res):  # 重写 _exec，加入重试循环
        for self.cur_retry in range(self.max_retries):  # 循环最多 max_retries 次，self.cur_retry 记录当前第几次（从 0 开始）
            try: return self.exec(prep_res)  # 尝试执行，成功则直接返回结果
            except Exception as e:  # 捕获任意异常
                if (self.cur_retry == self.max_retries - 1): return self.exec_fallback(prep_res, e)  # 已是最后一次重试，调用兜底方法
                if self.wait > 0: time.sleep(self.wait)  # 未达最大次数，等待指定秒数后进入下一次循环

class BatchNode(BaseNode):  # 批处理节点：对列表中的每个元素分别执行父类的 _exec
    def _exec(self, items): return[super(BatchNode, self)._exec(i) for i in (items or [])]  # 列表推导式：遍历 items（为 None 时用空列表），对每项调用 BaseNode._exec，返回结果列表

class Flow(BaseNode):  # 流程编排器，继承 BaseNode，将多个节点按 action 连接成图并依次执行
    def __init__(self, start = None): super().__init__(); self.start_node = start  # start_node：流程的入口节点
    def start(self, start): self.start_node = start; return start  # 设置入口节点，返回该节点（方便链式调用）
    def get_next_node(self, curr, action):  # 根据当前节点和 action 查找下一个节点
        nxt = curr.successors.get(action or 'default')  # 在当前节点的后继映射中查找；action 为 None 时使用 'default'
        if not nxt and curr.successors: warnings.warn(f"Flow end: '{action}' not found in {list(curr.successors)}")  # 找不到对应 action 但存在其他后继节点时，发出警告
        return nxt  # 返回下一节点，找不到则返回 None（流程结束）
    def _orch(self, shared, params = None):  # 编排核心：从 start_node 出发，按 action 链式执行所有节点
        curr, p, last_action = copy.copy(self.start_node), (params or {**self.params}), None  # 浅拷贝起始节点（避免污染原节点状态），初始化参数字典和上一个 action
        while curr:  # 当存在当前节点时循环
            curr, p, last_action = self.get_next_node(curr, last_action), curr.prep(shared, p), curr.exec(p)  # Python 先求值右侧所有表达式再赋值：获取下一节点、执行当前节点的 prep 和 exec
            while curr: curr.set_params(p); last_action = curr._run(shared); curr = copy.copy(self.get_next_node(curr, last_action))  # 内层循环：为节点设置参数，运行节点，再取下一节点，直到无后继
            return last_action  # 返回最后一个 action
    def _run(self, shared): p = self.prep(shared); o = self._orch(shared); return self.post(shared, p, o)  # 运行流程：先执行 Flow 自身的 prep，再编排所有节点，最后执行 post
    def post(self, shared, prep_res, exec_res): return exec_res  # Flow 的 post 默认直接返回编排结果（即最后一个 action）
