import { OrdersPage } from "../../../components/orders";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <OrdersPage id={(await params).id} />;
}
