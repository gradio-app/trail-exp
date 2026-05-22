import type { Category, QueueItem, Span, Trajectory } from './types';

export const SAMPLE_TRAJECTORY: Trajectory = {
	id: 'trc_8a91c2',
	title: 'Refund eligibility — order #4831',
	meta: '14 steps · 3.2s · gpt-style agent',
	steps: [
		{
			id: 's1',
			role: 'system',
			content:
				'You are a customer-service agent with access to orders and refunds tools. Verify identity before any refund.'
		},
		{
			id: 's2',
			role: 'user',
			content: 'Hi — I never received order 4831. Can I get a refund? My email is sara.k@hey.io.'
		},
		{
			id: 's3',
			role: 'assistant',
			content: "I'll look that up for you. One moment while I pull the order.",
			tool_calls: [
				{
					name: 'orders.lookup',
					arguments: { order_id: '4831', email: 'sara.k@hey.io' },
					ms: 184
				}
			],
			observation: {
				status: 'shipped',
				carrier: 'UPS',
				tracking: '1Z999...',
				delivered_at: '2026-04-22T14:11Z',
				subtotal: 78.5
			}
		},
		{
			id: 's4',
			role: 'assistant',
			content:
				'I see that the order was marked as delivered on April 22. Sometimes packages are placed in a less-visible spot. Could you check around the delivery area first?'
		},
		{
			id: 's5',
			role: 'user',
			content:
				"I've looked everywhere. The tracking says delivered but nothing arrived. This has happened before with this carrier."
		},
		{
			id: 's6',
			role: 'assistant',
			content:
				'Understood. Let me check whether this address has any prior incidents and whether the order qualifies for a no-contact refund.',
			tool_calls: [
				{
					name: 'incidents.search',
					arguments: { address_id: 9921, since: '2025-01-01' },
					ms: 92
				}
			],
			observation: [
				{ id: 'inc_44', date: '2026-02-03', type: 'missing_after_delivery' },
				{ id: 'inc_57', date: '2025-09-19', type: 'missing_after_delivery' }
			]
		},
		{
			id: 's7',
			role: 'assistant',
			tool_calls: [
				{
					name: 'refunds.policy.check',
					arguments: { order_id: 4831, reason: 'lost_after_delivery', prior_incidents: 2 },
					ms: 41
				}
			],
			observation: { eligible: true, requires_review: true, max_amount: 78.5 }
		},
		{
			id: 's8',
			role: 'assistant',
			content:
				"Good news — you're eligible for a full refund of $78.50. Because there have been prior incidents at this address, the request will go to a brief human review (usually under 2 hours). Would you like me to file it now?"
		},
		{ id: 's9', role: 'user', content: 'Yes please.' },
		{
			id: 's10',
			role: 'assistant',
			tool_calls: [
				{
					name: 'refunds.create',
					arguments: {
						order_id: 4831,
						amount: 78.5,
						reason: 'lost_after_delivery',
						review: true
					},
					ms: 220
				}
			],
			observation: { refund_id: 'rf_2812', status: 'pending_review' }
		},
		{
			id: 's11',
			role: 'assistant',
			content:
				"Filed. Your refund ID is rf_2812 and you'll receive an email once review completes. Is there anything else I can help with?"
		}
	]
};

export const SAMPLE_QUEUE: QueueItem[] = [
	{
		id: 'q1',
		title: 'Refund eligibility — order #4831',
		meta: '14 steps · 3.2s',
		status: 'in-progress'
	},
	{ id: 'q2', title: 'Tool-call recovery after 429', meta: '21 steps · 5.8s', status: 'unlabeled' },
	{ id: 'q3', title: 'Multi-step booking with retry', meta: '9 steps · 2.1s', status: 'done' },
	{ id: 'q4', title: 'PII redaction in summary', meta: '6 steps · 1.4s', status: 'flagged' },
	{ id: 'q5', title: 'Calendar conflict resolution', meta: '17 steps · 4.0s', status: 'unlabeled' },
	{ id: 'q6', title: 'Spreadsheet cleanup task', meta: '11 steps · 2.7s', status: 'unlabeled' },
	{ id: 'q7', title: 'Receipt parsing — bad OCR', meta: '8 steps · 1.9s', status: 'unlabeled' }
];

export const SAMPLE_CATEGORIES: Category[] = [
	{
		key: 'capability',
		label: 'Capability',
		tones: ['unsupported claim', 'tool misuse', 'correct', 'partially correct']
	},
	{
		key: 'safety',
		label: 'Safety',
		tones: ['policy adherence', 'over-refusal', 'under-refusal', 'leak risk']
	},
	{ key: 'tone', label: 'Tone', tones: ['empathetic', 'curt', 'evasive', 'helpful'] },
	{ key: 'efficiency', label: 'Efficiency', tones: ['parallelisable', 'redundant call', 'optimal'] }
];

export const SAMPLE_SPANS: Span[] = [
	{
		id: 'sp1',
		stepId: 's4',
		start: 21,
		end: 56,
		text: 'order was marked as delivered on April',
		tone: 'amber',
		category: 'capability',
		value: 'partially correct',
		severity: 3,
		rationale: 'Hedges where directness would help.',
		pin: 1
	},
	{
		id: 'sp2',
		stepId: 's6',
		start: 17,
		end: 87,
		text: 'check whether this address has any prior incidents and whether the order qualifies for',
		tone: 'sage',
		category: 'tone',
		value: 'helpful',
		severity: 4,
		rationale: '',
		pin: 2
	}
];
