import ClientAccountPage from './ClientAccountPage';

// /client/subscriptions opens the unified account hub directly on the Assinaturas tab
export default function MySubscriptionsPage() {
    return <ClientAccountPage defaultTab="subscriptions" />;
}
