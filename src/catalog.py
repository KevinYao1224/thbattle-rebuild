"""Build a source index from an immutable Git tree; never import the game."""

import argparse
import ast
from collections import Counter
from io import BytesIO
from pathlib import Path
import re
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'analysis/catalog.md'
REVISION = (ROOT / 'upstream.sha').read_text(encoding='ascii').strip()
SOURCE = f'https://github.com/feisuzhu/thbattle/blob/{REVISION}'
THB = 'src/thb/'


def sources(repo: Path) -> dict[str, ast.Module]:
    if not re.fullmatch('[0-9a-f]{40}', REVISION):
        raise ValueError('upstream.sha 必须是完整的 Git 提交 ID')
    data = subprocess.check_output([
        'git', '-C', str(repo), 'archive', '--format=tar', REVISION, 'src', 'backend',
    ])
    with tarfile.open(fileobj=BytesIO(data), mode='r:') as archive:
        return {
            entry.name: ast.parse(archive.extractfile(entry).read(), filename=entry.name)
            for entry in archive if entry.isfile() and entry.name.endswith('.py')
        }


def assignments(node):
    for child in node.body:
        if isinstance(child, ast.Assign):
            targets = child.targets
        elif isinstance(child, ast.AnnAssign) and child.value is not None:
            targets = [child.target]
        else:
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                yield target.id, child.value


def classes(modules, prefix):
    for path, module in modules.items():
        if path.startswith(prefix):
            for node in module.body:
                if isinstance(node, ast.ClassDef):
                    yield path, node


def link(path, node, text):
    return f'[{text}]({SOURCE}/{path}#L{node.lineno})'


def deck_counts(module):
    decks = {}
    for name, value in assignments(module):
        if name not in ('card_definition', 'kof_card_definition'):
            continue
        # The debug override is an empty list repeated N times, then `or` the original.
        if isinstance(value, ast.BoolOp) and isinstance(value.op, ast.Or):
            first, fallback = value.values
            if (isinstance(first, ast.BinOp) and isinstance(first.op, ast.Mult)
                    and isinstance(first.left, ast.List) and not first.left.elts
                    and isinstance(fallback, ast.Name) and fallback.id == name and name in decks):
                continue
        if not isinstance(value, ast.List):
            raise ValueError(f'无法静态确定牌堆 {name}，行 {value.lineno}')
        decks[name] = Counter(row.elts[0].id for row in value.elts)
    return decks['card_definition'], decks['kof_card_definition']


def character_rows(modules):
    # A file, a Meta class, and a registered character are three different things.
    imported = {
        alias.name for n in modules[THB + 'characters/__init__.py'].body
        if isinstance(n, ast.ImportFrom) and n.level == 1 and n.module is None
        for alias in n.names
    }
    for path, node in classes(modules, THB + 'characters/'):
        if not any(isinstance(b, ast.Name) and b.id == 'Character' for b in node.bases):
            continue
        tags = []
        for d in node.decorator_list:
            if (isinstance(d, ast.Call) and ast.unparse(d.func) == 'register_character_to'
                    and Path(path).stem in imported):
                tags = [ast.literal_eval(a) for a in d.args]
        yield path, node, tags


def handler_gaps(rules):
    defined = {cls.name for _, cls in rules}
    for path, cls in rules:
        for field, value in assignments(cls):
            if field in ('execute_before', 'execute_after'):
                for target in ast.literal_eval(value):
                    if target not in defined:
                        yield link(path, cls, cls.name), field, target


def render(modules):
    rules = [(p, c) for p, c in classes(modules, THB) if not p.startswith(THB + 'meta/')]
    meta = {}
    for path, cls in classes(modules, THB + 'meta/'):
        for d in cls.decorator_list:
            if isinstance(d, ast.Call) and ast.unparse(d.func) == 'ui_meta':
                key = ast.unparse(d.args[0]).split('.')[-1]
                if 'name' in (values := dict(assignments(cls))) and isinstance(values['name'], ast.Constant):
                    meta[key] = link(path, cls, values['name'].value)

    characters = list(character_rows(modules))
    pools = Counter(tag for _, _, tags in characters for tag in tags)
    standard, kof = deck_counts(modules[THB + 'cards/definition.py'])
    names = dict(assignments(modules[THB + '__init__.py']))['modelst']
    modes = {c.name: (p, c) for p, c in rules if p.startswith(THB + 'thb')}
    lines = [
        '# Python 内容索引', '',
        f'由 `python -m src.catalog ../thbattle --write` 生成。上游 [固定版本]({SOURCE}/README.md)；不手改。', '',
        '类名链接到执行定义，中文名链接到 Meta。登记、候选、对局中实际可用是三个不同口径。', '',
        '## 正式模式', '', '| ID | 真人席位 | 入口 |', '|---|---:|---|',
    ]
    for item in names.elts:
        path, cls = modes[item.id]
        values = dict(assignments(cls))
        lines.append(f"| {link(path, cls, item.id)} | {values['n_persons'].value} | {values['bootstrap'].id} |")

    rows = []
    skills = set()
    for path, cls, tags in characters:
        values = dict(assignments(cls))
        fields = {k: [n.id for n in values[k].elts] if k in values else []
                  for k in ('skills', 'boss_skills', 'eventhandlers')}
        if tags:
            skills.update(fields['skills'], fields['boss_skills'])
        columns = [link(path, cls, cls.name), meta[cls.name], ', '.join(tags) or '**未注册**',
                   str(values['maxlife'].value)]
        columns.extend(', '.join(items) or '—' for items in fields.values())
        rows.append('| ' + ' | '.join(columns) + ' |')
    lines.extend([
        '', '## 角色与技能', '',
        f'直接派生 {len(characters)}，入口导入且有注册装饰器 {sum(bool(tags) for _, _, tags in characters)}；'
        f'注册类直接列出的初始技能与 BOSS 附加技能共 {len(skills)} 个不同标识，不含运行期再赋予的技能。', '',
        '标签可重叠：' + '、'.join(f'`{k}` {v}' for k, v in sorted(pools.items())) + '。负标签是排除条件。', '',
        '| 类 | 名称 | 注册标签 | 体力上限 | 初始技能 | BOSS 附加 | 角色监听 |',
        '|---|---|---|---:|---|---|---|', *rows, '', '## 实体牌', '',
        f'标准 {standard.total()} 张 / {len(standard)} 种；KOF {kof.total()} 张 / {len(kof)} 种。'
        '按类计复本，不折叠相同花色点数；完整次序以固定版牌表为准。', '',
        '| 类 | 名称 | 标准 | KOF | 分类 | 目标函数 | 动作 | 装备技能 |', '|---|---|---:|---:|---|---|---|---|',
    ])
    for path, cls in classes(modules, THB + 'cards/definition.py'):
        if not any(ast.unparse(d) == 'physical_card' for d in cls.decorator_list):
            continue
        values = dict(assignments(cls))
        columns = [link(path, cls, cls.name), meta[cls.name], str(standard[cls.name]), str(kof[cls.name]),
                   ', '.join(ast.literal_eval(values['category']))]
        columns.extend(ast.unparse(values[k]) if k in values else '—'
                       for k in ('target', 'associated_action', 'equipment_skill'))
        lines.append('| ' + ' | '.join(columns) + ' |')

    gaps = list(handler_gaps(rules))
    lines.extend([
        '', '## 事件顺序缺口', '',
        f'共 {len(gaps)} 条顺序约束引用了规则目录下不存在的顶层类名。包含未启用角色；'
        '这不是同时生效的冲突数。未模拟运行时装配、分组和动态订阅。', '',
        '| 声明者 | 约束 | 缺失的名字 |', '|---|---|---|',
        *[f'| {owner} | {field} | {target} |' for owner, field, target in gaps],
        '', '## 测试声明', '',
        f"AST 读取 src/ 与 backend/ 下共 {len(modules)} 个 Python 文件。下表按文件列出以 test 开头的函数/方法数，"
        '不是收集、通过或覆盖率；src/pytest.ini 默认排除 fuzz。', '', '| 文件 | 声明数 |', '|---|---:|',
    ])
    for path, tree in sorted(modules.items()):
        if not (Path(path).name.startswith('test_') or path.endswith('/tests.py')):
            continue
        count = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test')
                    for n in ast.walk(tree))
        lines.append(f'| [{path}]({SOURCE}/{path}) | {count} |')
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path, help='含固定提交的上游 Git 仓库')
    parser.add_argument('--write', action='store_true', help='更新索引；默认只对照')
    args = parser.parse_args()
    content = render(sources(args.repo))
    if args.write:
        CATALOG.write_text(content, encoding='utf-8', newline='\n')
    elif CATALOG.read_text(encoding='utf-8') != content:
        raise SystemExit('索引不一致；检查上游版本和生成器，确认后使用 --write。')
    print(f'{REVISION[:8]}: {CATALOG.name} OK')


if __name__ == '__main__':
    main()
