import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";

export function authHref(page: "/login" | "/signup", returnTo: string | null) {
	return returnTo ? `${page}?returnTo=${encodeURIComponent(returnTo)}` : page;
}

function localReturnPath(value: string | null): string | null {
	if (
		!value?.startsWith("/") ||
		value.startsWith("//") ||
		value.includes("\\")
	) {
		return null;
	}

	const origin = "https://local.invalid";
	try {
		const url = new URL(value, origin);
		if (url.origin !== origin || url.pathname.startsWith("//")) return null;
		return `${url.pathname}${url.search}${url.hash}`;
	} catch {
		return null;
	}
}

export function useAuthReturn(signedIn: boolean) {
	const searchParams = useSearchParams();
	const router = useRouter();
	const returnTo = localReturnPath(searchParams.get("returnTo"));

	useEffect(() => {
		if (signedIn) router.replace(returnTo ?? "/");
	}, [signedIn, returnTo, router]);

	return returnTo;
}
