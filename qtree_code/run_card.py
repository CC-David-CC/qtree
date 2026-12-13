def card(row):
    result = row['code'].get('result') or {}
    tests = 0
    for check in result.get('suite', []):
        if check.get('passed') and isinstance(check.get('tests'), int):
            tests += check['tests']
    for member in result.get('repositories', {}).values():
        for check in member.get('suite', []):
            if check.get('passed') and isinstance(check.get('tests'), int):
                tests += check['tests']
    branches = []
    if row['state'] == 'completed' and result.get('status') == 'verified':
        if result.get('branch'):
            branches.append(result['branch'])
        for alias in sorted(result.get('repositories', {})):
            b = result['repositories'][alias].get('branch')
            if b and b not in branches:
                branches.append(b)
    return dict(
        project=row['project'],
        run=row['rid'],
        state=row['state'],
        cc=row['charged'],
        tests=tests,
        rejected=len(row['code'].get('rejections', [])),
        branches=branches,
    )
