import React from 'react';
import { ArrowUpRight, Sparkles } from 'lucide-react';
import type { CaseSummary } from './Workspace';

export const caseTabs = ['调查', '现场证据', '处置与复验', '交班与报告'] as const;
export type CaseTab = typeof caseTabs[number];

export type NextStep = {
  title: string;
  detail: string;
  tab: CaseTab;
  mine?: boolean;
  action?: string;
  deadline?: number;
  receipt?: number;
  draft?: string;
  target?: string;
  claim?: boolean;
};

export function caseNextStep(c: CaseSummary, member: string): NextStep {
  const mine = c.owner === member;
  const step = (title: string, detail: string, tab: CaseTab, options: Partial<NextStep> = {}): NextStep =>
    ({ title, detail, tab, ...options, mine: c.next_owner===undefined ? options.mine : c.next_owner===member && (c.editable || c.can_accept_handoff) });
  if (c.can_accept_handoff) {
    return step('确认接班', '接班前核对调查进度、未完成动作和复查条件。', '交班与报告', { mine: true });
  }
  if (c.closed) return step('查看归档与验证报告', '可以查看结论、现场回执和历史证据。', '交班与报告', { target: 'case-report' });
  if (c.background_action) {
    return step('查看后台命令', '等待同一动作的退出回执。可继续从派工记录给原专项员工补充线索。',
      '处置与复验', {action:c.background_action});
  }
  if (c.unknown_action) {
    return step(c.can_approve ? '按原动作编号核查' : '查看待核查动作',
      '现场结果未知。核查原动作的回执，避免重复下发。', '处置与复验',
      { mine: c.can_approve && (mine || !c.owner), action: c.unknown_action });
  }
  if (c.unsettled) return step('查看动作进度', '现场正在处理，等待当前动作的回执。', '处置与复验');
  if (c.handoff) return step('查看交班单', '等待 ' + c.handoff_to + ' 确认接班。', '交班与报告');
  if (c.interrupted_seq && !c.active && !c.takeover && !c.attention) {
    return step('查看中断并重新调查', '上次调用未能完成。可从原记录重新发起调查。', '调查', {target:'interrupted-investigation'});
  }
  if (c.expired_action && !c.proposals?.length && !c.takeover) {
    return step('查看已过期提案', '重新核对现场条件后，可提交新提案供审批。', '处置与复验', {action:c.expired_action});
  }
  if (!c.owner && c.origin === 'alert') {
    return c.editable
      ? step('认领告警', '认领后由你跟进本案，HyperAgent 继续调查。', '交班与报告',
        { mine: c.duty_recipient === member, claim: true })
      : step('查看告警', '查看告警、现场和接手进度。', '调查');
  }
  if (c.takeover) return step('查看人工接管', '现场写操作已暂停，仍可查看现有证据。', '交班与报告', { mine });
  if (c.review_due) {
    return step('复查现场', '已到约定的复查时间。', '处置与复验', { mine, deadline: c.review_deadline });
  }
  const proposals = c.proposals || [];
  const eligible = (p: typeof proposals[number]) => c.can_approve && !(p.command && p.requester === member);
  const proposal = proposals.find(p => eligible(p) && p.reviewer === member)
    || proposals.find(p => eligible(p) && !p.reviewer)
    || proposals.find(eligible) || proposals[0];
  if (proposal) {
    return eligible(proposal)
      ? step('审阅待批处置', '先核对对象、影响和复验条件，再由审批人确认。', '处置与复验',
        { mine: proposal.reviewer ? proposal.reviewer === member : mine || !c.owner,
          action: proposal.id, deadline: proposal.deadline })
      : step('查看待批方案', proposal.reviewer ? '等待 ' + proposal.reviewer + ' 审批。' : '等待有批准资格的成员审阅。', '处置与复验',
        { action: proposal.id, deadline: proposal.deadline });
  }
  if (c.attention) return step('回答本案待办', c.attention.question, '调查',
    {mine: c.editable && mine, target:'attention-'+c.attention.seq, deadline:c.attention.deadline});
  if (c.waiting) return step('查看员工等待事项', '打开派工记录，核对待补的材料或确认。', '调查', { mine: c.editable && mine });
  if (c.verification_seq) {
    return step(c.editable ? '核对独立复验' : '查看独立复验', '已收到符合验收条件的新回执。可核对证据，或先整理交班。', '处置与复验',
      { mine: c.editable && mine, receipt: c.verification_seq });
  }
  if (c.has_execution) {
    return step(c.verification?.state==='failed' ? '查看复验失败' : c.active || !c.editable ? '跟进独立复验' : '请 HyperAgent 补充复验',
      c.verification_overdue?'独立复验已超时。请核对连接器，取得新的业务回执。':
      c.verification?.message||'现场动作已有回执。还需要独立员工对原对象重新取证。', '处置与复验',
      { mine: !c.active && c.editable && mine,
        draft: !c.active && c.editable ? '请按本案获批处置冻结的验收条件，安排独立复验，由未提交本次处置的专项员工对同一对象重新取证，并将依据回报给我。' : undefined });
  }
  if (c.active) return step('跟进 HyperAgent 调查', '查看总控委派、员工进度和已经取得的证据。', '调查');
  if (c.evidence_count) return c.editable
    ? step('追问关键证据', '让总控说明现有回执能证实什么、还缺哪些证据。', '现场证据',
      { draft: '请结合本案最新证据说明，哪些事实已经证实，哪些仍需调查？请引用对应回执编号。' })
    : step('查看现场证据', '核对发现来自哪个对象、时段和来源。', '现场证据');
  return step('查看调查进展', '查看原始委托和当前回报，再决定是否补充信息。', '调查');
}

export function CaseNextStep({ step, follow }: {step: NextStep; follow: (step: NextStep) => void}) {
  return <div className="case-next-step" data-testid="aidc-next-step">
    <div className="case-next-caption"><Sparkles aria-hidden/>下一步推荐</div>
    <p>{step.detail}</p>
    <button onClick={() => follow(step)}>{step.title}<ArrowUpRight aria-hidden/></button>
  </div>;
}
