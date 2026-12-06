"use client";

import { Heart } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/auth/AuthContext";
import { Button } from "@/components/ui/button";
import {
	ApiRequestError,
	getPostLikes,
	type LikeState,
	setPostLike,
} from "@/lib/api";
import { cn } from "@/lib/utils";

export function LikeButton({ postId }: { postId: string }) {
	const { user, loading } = useAuth();
	return (
		<ArticleLike
			key={`${postId}:${user?.id ?? "guest"}`}
			postId={postId}
			signedIn={Boolean(user)}
			authLoading={loading}
		/>
	);
}

function ArticleLike({
	postId,
	signedIn,
	authLoading,
}: {
	postId: string;
	signedIn: boolean;
	authLoading: boolean;
}) {
	const router = useRouter();
	const { refreshSession } = useAuth();
	const [likes, setLikes] = useState<LikeState | null>(null);
	const [loadFailed, setLoadFailed] = useState(false);
	const [saving, setSaving] = useState(false);
	const activeRead = useRef<AbortController | null>(null);

	const loadLikes = useCallback(() => {
		activeRead.current?.abort();
		const controller = new AbortController();
		activeRead.current = controller;
		setLoadFailed(false);
		setLikes(null);
		void getPostLikes(postId, controller.signal)
			.then((result) => {
				if (!controller.signal.aborted) setLikes(result);
			})
			.catch(() => {
				if (!controller.signal.aborted) setLoadFailed(true);
			});
	}, [postId]);

	useEffect(() => {
		if (authLoading) return;
		loadLikes();
		return () => activeRead.current?.abort();
	}, [authLoading, loadLikes]);

	async function handleClick() {
		if (!signedIn) {
			router.push("/login");
			return;
		}
		if (loadFailed) {
			loadLikes();
			return;
		}
		if (!likes || saving) return;

		setSaving(true);
		try {
			setLikes(await setPostLike(postId, !likes.liked));
		} catch (error) {
			if (error instanceof ApiRequestError && error.status === 401) {
				await refreshSession().catch(() => null);
				toast.error(
					"Your session expired. Sign in again to like this article.",
				);
			} else {
				toast.error(
					error instanceof Error
						? error.message
						: "Could not update your like.",
				);
			}
			loadLikes();
		} finally {
			setSaving(false);
		}
	}

	const liked = signedIn && Boolean(likes?.liked);
	return (
		<Button
			type="button"
			variant="outline"
			size="sm"
			aria-pressed={signedIn && !loadFailed ? liked : undefined}
			disabled={authLoading || saving || (signedIn && !likes && !loadFailed)}
			onClick={() => void handleClick()}
			className={cn(
				"rounded-full border-border px-3",
				liked && "border-hue-4/40 bg-hue-4-wash text-foreground",
			)}
		>
			<Heart
				aria-hidden="true"
				className={cn("size-3.5", liked && "fill-hue-4 text-hue-4")}
			/>
			{signedIn && loadFailed ? "Retry likes" : "Like"}
			{likes && <span className="tabular-nums">{likes.count}</span>}
		</Button>
	);
}
