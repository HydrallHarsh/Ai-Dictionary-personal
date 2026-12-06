import { AuthPageFrame } from "@/components/auth/AuthPageFrame";
import { SignupForm } from "@/components/signup-form";

export default function SignupPage() {
	return (
		<AuthPageFrame
			title="Create an account"
			description="Save articles from the archive so you can come back to them later."
		>
			<SignupForm />
		</AuthPageFrame>
	);
}
