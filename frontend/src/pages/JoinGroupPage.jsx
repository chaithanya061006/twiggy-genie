import { useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Users, Loader2, ShieldAlert } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';

export function JoinGroupPage() {
  const [searchParams] = useSearchParams();
  const inviteToken = searchParams.get('token') || '';
  const { isAuthenticated, token } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const [error, setError] = useState('');
  const [joining, setJoining] = useState(false);

  useEffect(() => {
    if (!isAuthenticated || !inviteToken) return;
    let cancelled = false;
    const run = async () => {
      setJoining(true);
      setError('');
      try {
        const grp = await apiRequest('/groups/join', {
          method: 'POST',
          token,
          body: { invite_token: inviteToken },
        });
        if (!cancelled) {
          toast.success(`Joined "${grp.name}"!`);
          navigate(`/groups/${grp.id}`, { replace: true });
        }
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setJoining(false);
      }
    };
    run();
    return () => {
      cancelled = true;
    };
  }, [isAuthenticated, inviteToken, token, navigate, toast]);

  if (!inviteToken) {
    return (
      <div className="mx-auto max-w-md px-4 py-16 text-center">
        <ShieldAlert className="mx-auto h-10 w-10 text-amber-500" />
        <h1 className="mt-3 text-xl font-extrabold text-stone-900">Missing Invite Token</h1>
        <p className="mt-1 text-sm text-stone-600">
          This group invite link looks incomplete. Ask the host to copy a fresh link.
        </p>
        <Link
          to="/groups"
          className="mt-5 inline-flex rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-bold text-white"
        >
          Go to Groups
        </Link>
      </div>
    );
  }

  if (!isAuthenticated) {
    const returnTo = `/groups/join?token=${encodeURIComponent(inviteToken)}`;
    return (
      <div className="mx-auto max-w-md px-4 py-16 text-center">
        <span className="mx-auto inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-orange-50 text-orange-600">
          <Users className="h-6 w-6" />
        </span>
        <h1 className="mt-4 text-2xl font-extrabold text-stone-900">
          You&apos;re Invited to a Group Order
        </h1>
        <p className="mt-2 text-sm text-stone-600">
          Sign in or create an account so Twiggy Genie can enforce your personal diet &amp; allergen
          guardrails on every item.
        </p>
        <div className="mt-6 flex flex-col gap-2.5">
          <Link
            to="/login"
            state={{ from: returnTo }}
            className="rounded-xl bg-orange-600 px-5 py-3 text-sm font-bold text-white hover:bg-orange-700"
          >
            Sign in to Join
          </Link>
          <Link
            to="/register"
            state={{ from: returnTo }}
            className="rounded-xl border border-stone-300 bg-white px-5 py-3 text-sm font-semibold text-stone-800 hover:bg-stone-50"
          >
            Create Account
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-md px-4 py-16 text-center">
      {joining ? (
        <>
          <Loader2 className="mx-auto h-8 w-8 animate-spin text-orange-600" />
          <p className="mt-3 text-sm font-semibold text-stone-700">Joining group order…</p>
        </>
      ) : error ? (
        <>
          <ShieldAlert className="mx-auto h-10 w-10 text-rose-500" />
          <h1 className="mt-3 text-xl font-extrabold text-stone-900">Could Not Join Group</h1>
          <p className="mt-1 text-sm text-rose-700">{error}</p>
          <Link
            to="/groups"
            className="mt-5 inline-flex rounded-xl bg-stone-900 px-5 py-2.5 text-sm font-bold text-white"
          >
            Back to Groups
          </Link>
        </>
      ) : null}
    </div>
  );
}
