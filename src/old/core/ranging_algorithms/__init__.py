# core/ranging_algorithms/__init__.py
from typing import Protocol
from ..models import ProbeSignal, RawRecording, RangingResult


class RangingAlgorithm(Protocol):
    """
    TODO:所有测距算法的统一接口。
    """

    name: str

    def estimate(self, *args, **kwargs) -> RangingResult:
        """
        输入录音/探测信号，输出测距结果。
        具体参数由子类自行约定。
        """
        ...
