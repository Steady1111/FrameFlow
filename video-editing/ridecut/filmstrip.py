"""Time windows over original media. Never split or rewrite the source file."""
from dataclasses import dataclass
from pathlib import Path
from .catalog import WINDOW_US, file_fingerprint
from .plan import Shot
from .render import render_timeline


@dataclass(frozen=True)
class Original:
    file: Path
    work: Path
    asset_id: str
    duration: int
    fingerprint: str

    def verify(self):
        if not self.file.is_file():
            raise ValueError('原片离线，请在项目管理中重新定位')
        if self.fingerprint and file_fingerprint(self.file) != self.fingerprint:
            raise ValueError('原片已变化，请重新登记素材')

    def window(self, index):
        if type(index) is not int or not 0 <= index * WINDOW_US < self.duration:
            raise ValueError('切片超出原片范围')
        start = index * WINDOW_US
        return start, min(self.duration, start + WINDOW_US)

    def nearby(self, at):
        if type(at) is not int or not 0 <= at < self.duration:
            raise ValueError('播放位置超出原片范围')
        count = (self.duration + WINDOW_US - 1) // WINDOW_US
        center = at // WINDOW_US
        first = max(0, min(center - 3, count - 7))
        items = []
        for i in range(first, min(first + 7, count)):
            start, end = self.window(i)
            items.append(dict(index=i, start_us=start, end_us=end, asset_id=self.asset_id))
        return dict(items=items, count=count, center=center, duration=self.duration)

    def proxy(self, index, digest):
        start, end = self.window(index)
        out = self.work / 'preview' / (digest + '.mp4')
        if not out.exists():
            render_timeline([Shot(self.file, start/1e6, (end-start)/1e6)],
                            dict(size=[768, 432], fps_num=30, fps_den=1), out)
        return out
