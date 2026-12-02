"""Bounded-cardinality cumulative Prometheus histogram (seconds)."""
from bisect import bisect_left


class Histogram:
    def __init__(self, name, bounds=(.005,.01,.025,.05,.1,.25,.5,1.,2.,5.,10.,30.,120.)):
        self.name = name
        self.bounds = tuple(bounds)
        self.bins = [0] * (len(bounds) + 1)
        self.total = 0.

    def observe(self, seconds):
        self.bins[bisect_left(self.bounds, seconds)] += 1
        self.total += seconds

    def render(self):
        rows = [f'# TYPE {self.name} histogram']
        cumulative = 0
        for bound, count in zip((*self.bounds, '+Inf'), self.bins):
            cumulative += count
            rows.append(f'{self.name}_bucket{{le="{bound}"}} {cumulative}')
        rows += [f'{self.name}_sum {self.total:.9f}', f'{self.name}_count {cumulative}']
        return rows
