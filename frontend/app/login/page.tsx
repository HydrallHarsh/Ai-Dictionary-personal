import { AuthPageFrame } from "@/components/auth/AuthPageFrame";
import { LoginForm } from "@/components/login-form";

export default function LoginPage() {
	return (
		<AuthPageFrame
			title="Sign in"
			description="Pick up where you left off and find the articles you’ve saved."
		>
			<LoginForm />
		</AuthPageFrame>
	);
}
