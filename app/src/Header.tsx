import { Link } from 'react-router-dom';
import '../styles/global.css';

export default function Header() {
  return (
    <header className='header-container'>
      <nav className='header-nav'>
        <ul className='header-nav-list'>
          <li className='header-nav-item'><Link to='/'>Home</Link></li>
          <li className='header-nav-item'><Link to='/antiques-collectibles-gifts-b214'>Antiques & Collectibles</Link></li>
          <li className='header-nav-item'><Link to='/antiques-b838_0'>Antiques</Link></li>
          <li className='header-nav-item'><Link to='/coins-and-paper-money-b217_0'>Coins & Paper Money</Link></li>
          <li className='header-nav-item'><Link to='/gifts-b503_0'>Gifts</Link></li>
          <li className='header-nav-item'><Link to='/sovenirs-b215_0'>Sovénirs</Link></li>
          <li className='header-nav-item'><Link to='/sports-memorabilia-b218_0'>Sports Memorabilia</Link></li>
        </ul>
      </nav>
    </header>