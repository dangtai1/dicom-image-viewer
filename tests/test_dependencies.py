"""Enforce inward module boundaries from actual Python imports."""
import ast
from pathlib import Path
import unittest

class DependencyTests(unittest.TestCase):
    def test_module_boundaries_and_no_internal_cycles(self):
        root=Path(__file__).resolve().parents[1]/'src/medical_viewer'
        allowed={'core':{'core'},'presets':{'presets'},'rendering':{'core','presets','rendering'},'visualization':{'core','presets','rendering','visualization'},'controllers':{'core','presets','rendering','visualization','controllers'},'ui':{'config','core','presets','rendering','visualization','ui'}}
        graph={}
        for path in root.rglob('*.py'):
            module='medical_viewer.'+'.'.join(path.relative_to(root).with_suffix('').parts)
            layer=path.relative_to(root).parts[0]
            graph[module]=set()
            for node in ast.walk(ast.parse(path.read_text())):
                imports=[node.module or ''] if isinstance(node,ast.ImportFrom) else [n.name for n in node.names] if isinstance(node,ast.Import) else []
                for target in imports:
                    if layer=='core':
                        self.assertFalse(target.startswith(('vtk','trame')),f'{path}: {target}')
                    if target.startswith('medical_viewer.'):
                        graph[module].add(target)
                        if layer in allowed:
                            self.assertIn(target.split('.')[1],allowed[layer],f'{path}: {target}')
        visited=set()
        def visit(module,stack):
            self.assertNotIn(module,stack,f'import cycle: {stack} -> {module}')
            if module in visited:return
            for target in graph.get(module,()):visit(target,stack+[module])
            visited.add(module)
        for module in graph:visit(module,[])
