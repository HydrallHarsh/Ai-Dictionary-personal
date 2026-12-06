import Link from "next/link";
import { Suspense } from "react";

export function AuthPageFrame({
	title,
	description,
	children,
}: {
	title: string;
	description: string;
	children: React.ReactNode;
}) {
	return (
		<div className="relative isolate flex min-h-svh flex-col bg-background text-foreground">
			<div
				className="ambient-wash pointer-events-none absolute inset-x-0 top-0 h-[30rem]"
				aria-hidden="true"
			/>
			<header className="relative mx-auto flex w-full max-w-[1200px] items-center justify-between gap-4 px-5 py-5 sm:px-8">
				<Link
					href="/"
					className="flex items-center gap-2.5 font-bold tracking-tight"
				>
					<span className="size-1.5 rounded-full bg-brand" aria-hidden="true" />
					AI Dictionary
				</Link>
				<Link
					href="/blog"
					className="text-sm font-medium text-muted-foreground transition-colors hover:text-foreground"
				>
					Browse archive
				</Link>
			</header>
			<main className="relative mx-auto grid w-full max-w-[960px] flex-1 content-start gap-8 px-5 pt-10 pb-14 sm:px-8 md:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] md:content-center md:items-center md:gap-12 md:py-16 lg:gap-20">
				<div>
					<h1 className="text-4xl leading-[1.05] font-bold tracking-tighter sm:text-5xl lg:text-6xl">
						{title}
					</h1>
					<p className="mt-4 max-w-[32ch] text-base leading-relaxed text-muted-foreground sm:text-lg">
						{description}
					</p>
				</div>
				<div className="relative min-w-0 rounded-2xl border border-border bg-background/80 p-5 sm:p-8">
					<span
						className="rule-accent pointer-events-none absolute inset-x-3 top-0 h-px"
						aria-hidden="true"
					/>
					<Suspense>{children}</Suspense>
				</div>
			</main>
		</div>
	);
}
