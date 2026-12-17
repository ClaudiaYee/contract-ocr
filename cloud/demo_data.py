"""--demo 示例数据：账号、项目池和几份合成合同（虚构公司，密码均为 demo）。只在数据库为空时写入。"""
import time

USERS = [('zhangsan', '张三', '查询上传人员'), ('lisi', '李四', '查询上传人员'), ('wangwu', '王五', '查询上传人员'),
         ('zhaoliu', '赵六', '查询上传人员'), ('qianqi', '钱七', '查询上传人员'), ('sunba', '孙八', '项目池管理员'),
         ('zhoujiu', '周九', '角色管理员')]
PROJECTS = [('47106105', '星河支付科技有限公司', '2025 年度 SOC 2 Type 2 鉴证', 'SOC 鉴证', '6/13/2025'),
            ('47106233', '华澜医疗集团股份有限公司', '业财数据核查与内控测试', '业财数据核查', '8/2/2025'),
            ('47201018', '远帆物流股份有限公司', '信息系统一般控制（ITGC）测试', 'ITGC 测试', '3/20/2026')]
MEMBERS = [('47106105', 'zhangsan', 'EIC'), ('47106105', 'wangwu', '小秘书'), ('47106233', 'qianqi', 'EIC'),
           ('47106233', 'lisi', '小秘书'), ('47201018', 'zhaoliu', 'EIC'), ('47201018', 'wangwu', '小秘书')]
B = '示例咨询服务有限公司'
CONTRACTS = [
    ('47106105', 'wangwu', '星河支付 2025 年度 SOC 2 Type 2 鉴证业务约定书.txt',
     f'项目名称：星河支付 2025 年度 SOC 2 Type 2 鉴证\n甲方：星河支付科技有限公司\n乙方：{B}\n签订日期：2025年3月18日\n一、服务内容\n乙方就甲方“星河收单平台”的系统与控制，按照 AICPA 信任服务标准中的安全性与可用性原则，执行 SOC 2 类型二鉴证。\n二、报告期间\n2025年1月1日至2025年12月31日。\n三、子服务机构\n甲方使用第三方云服务商托管基础设施，本次鉴证对其采用剔除法。\n四、交付成果\nSOC 2 类型二鉴证报告（中英文）。\n五、验收\n乙方提交报告后，甲方应于10个工作日内书面确认，逾期未提出异议视为验收通过。'),
    ('47106233', 'lisi', '华澜医疗业财数据核查服务合同.txt',
     f'项目名称：华澜医疗业财数据核查服务\n甲方：华澜医疗集团股份有限公司\n乙方：{B}\n签订日期：2025年6月2日\n一、服务内容\n对 HIS 系统与财务系统之间的收入数据进行业财一致性核查，覆盖门诊、住院两条业务线。\n二、测试指标\n1. 收入数据完整性：HIS 结算记录与总账收入差异率不超过 0.5%；\n2. 准确性：按月抽样 60 笔，逐笔核对金额与科目；\n3. 及时性：结算数据于次日 T+1 入账。\n三、交付成果\n数据核查报告、差异清单及管理建议书。\n四、验收\n以双方签字的验收单为准。'),
    ('47201018', 'wangwu', '远帆物流 ITGC 测试服务合同.txt',
     f'项目名称：远帆物流 ITGC 测试服务\n甲方：远帆物流股份有限公司\n乙方：{B}\n签订日期：2026年1月15日\n一、服务范围\n对 SAP 系统及运输管理系统执行信息系统一般控制测试，包括访问控制、程序变更、计算机运行三个领域。\n二、测试指标\n访问控制：抽样 25 个新增账号，核对审批记录；离职账号 3 个工作日内停用。\n变更管理：抽样 25 项变更，核对测试与上线审批。\n三、交付成果\nITGC 测试报告与缺陷汇总表。\n四、验收\n乙方提交报告后 10 个工作日内确认，逾期视为验收。'),
    ('47106105', 'zhangsan', '星河支付 2024 年度 SOC 2 Type 1 鉴证业务约定书.txt',
     f'项目名称：星河支付 2024 年度 SOC 2 Type 1 鉴证\n甲方：星河支付科技有限公司\n乙方：{B}\n签订日期：2024年4月10日\n一、服务内容\n对“星河收单平台”控制设计的恰当性执行 SOC 2 类型一鉴证。\n二、基准日\n2024年6月30日。\n三、交付成果\nSOC 2 类型一鉴证报告（中文）。'),
]


def seed(store, index_contract):
    if store.users():
        return
    for uid, name, role in USERS:
        store.add_user(f'{uid}@example.com', name, role, 'demo')
    for row in PROJECTS:
        store.run('INSERT INTO projects VALUES(?,?,?,?,?)', row)
    for row in MEMBERS:
        store.run('INSERT INTO members VALUES(?,?,?)', row)
    for code, uploader, filename, text in CONTRACTS:
        cid = store.run("INSERT INTO contracts(code,uploader,filename,created,status) VALUES(?,?,?,?,'done')",
                        (code, uploader, filename, time.time()))
        index_contract(store, cid, text)
    store.log('wangwu', '上传', '远帆物流 ITGC 测试服务合同')
