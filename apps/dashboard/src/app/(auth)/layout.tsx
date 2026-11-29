import Link from "next/link";
import { Brand } from "@/components/shell/Brand";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { Icon, type IconName } from "@/components/ui/icons";

const POINTS: { icon: IconName; title: string; text: string }[] = [
	{ icon: "layers", title: "Evidence-based", text: "Every finding cites the source, SQL, schema or runtime behind it." },
	{ icon: "lock", title: "Private by default", text: "Scans belong only to your account." },
	{ icon: "database", title: "No setup required", text: "Point it at a repository and start scanning." },
];

export default function AuthLayout({ children }: { children: React.ReactNode }) {
	return (
		<div className="grid min-h-screen lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
			<aside className="relative hidden overflow-hidden bg-[#0a0d14] p-12 text-slate-200 lg:flex lg:flex-col">
				<div className="pointer-events-none absolute inset-0" style={{ background: "radial-gradient(42% 38% at 10% 6%, rgba(99,102,241,.38), transparent 70%), radial-gradient(36% 32% at 90% 94%, rgba(45,212,191,.16), transparent 70%)" }} />
				<div className="pointer-events-none absolute inset-0 opacity-[.05]" style={{ backgroundImage: "radial-gradient(#fff 1px, transparent 1px)", backgroundSize: "28px 28px" }} />
				<div className="pointer-events-none absolute inset-y-0 right-0 w-px bg-gradient-to-b from-transparent via-white/10 to-transparent" />

				<div className="relative shrink-0"><Brand onDark /></div>

				<div className="relative flex flex-1 items-center">
					<div className="max-w-md">
						<span className="inline-flex items-center gap-1.5 rounded-full bg-white/[.06] px-3 py-1 text-[11px] font-medium uppercase tracking-wider text-indigo-300 ring-1 ring-inset ring-white/10">
							<span className="h-1.5 w-1.5 rounded-full bg-indigo-400" />
							Database observability
						</span>
						<h2 className="mt-5 text-[2.1rem] font-semibold leading-[1.15] tracking-tight text-white">Database health, backed by evidence.</h2>
						<p className="mt-3 text-sm leading-relaxed text-slate-400">Correlates source code, schema, queries and runtime data to explain every finding.</p>

						<ul className="mt-9 border-t border-white/[.07]">
							{POINTS.map((p) => (
								<li key={p.title} className="flex items-start gap-3.5 border-b border-white/[.07] py-4">
									<span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-500/10 text-indigo-300 ring-1 ring-inset ring-indigo-400/20">
										<Icon name={p.icon} className="h-[15px] w-[15px]" />
									</span>
									<div>
										<div className="text-sm font-medium text-white">{p.title}</div>
										<div className="mt-0.5 text-[13px] text-slate-400">{p.text}</div>
									</div>
								</li>
							))}
						</ul>
					</div>
				</div>

				<p className="relative shrink-0 text-xs text-slate-500">Research project · IIT Jahangirnagar University</p>
			</aside>

			<main className="relative flex flex-col bg-canvas px-6 py-8 sm:px-12">
				<div className="flex items-center justify-between lg:justify-end">
					<Link href="/login" className="lg:hidden"><Brand /></Link>
					<ThemeToggle />
				</div>
				<div className="mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center py-10 fade-in">{children}</div>
			</main>
		</div>
	);
}
