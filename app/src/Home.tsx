import { useState, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ProductCard } from '../components/ProductCard';
import { getAllProducts } from '../api/products';
import '../styles/global.css';

export default function Home() {
  const [products, setProducts] = useState([]);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    const fetchProducts = async () => {
      const products = await getAllProducts();
      setProducts(products);
    };
    fetchProducts();
  }, []);

  return (
    <div className='home-container'>
      <h1 className='home-title'>Welcome to Mal.Div</h1>
      <div className='home-products'>
        {products.map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </div>
    </div>
  );
}