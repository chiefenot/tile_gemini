#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Реализация алгоритма размещения дерева NDF-1.00 на гексагональной сетке.
Соответствует ТЗ v.1.01-short.
"""

import json
import math
import random
import sys
from typing import List, Dict, Tuple, Optional, Any, Set

# Направления движения на гексагональной сетке (осевые координаты)
# N=(0,-1), NE=(1,-1), SE=(1,0), S=(0,1), SW=(-1,1), NW=(-1,0)
DIRECTIONS = {
    'N':  (0, -1),
    'NE': (1, -1),
    'SE': (1, 0),
    'S':  (0, 1),
    'SW': (-1, 1),
    'NW': (-1, 0)
}

DEFAULT_NEIGHBOR_ORDER = ['N', 'NE', 'SE', 'S', 'SW', 'NW']


def hex_add(a: Tuple[int, int], b: Tuple[int, int]) -> Tuple[int, int]:
    return a[0] + b[0], a[1] + b[1]


def hex_dist(a: Tuple[int, int], b: Tuple[int, int]) -> int:
    dq = a[0] - b[0]
    dr = a[1] - b[1]
    return (abs(dq) + abs(dr) + abs(dq + dr)) // 2


def get_hex_ring(center: Tuple[int, int], radius: int, neighbor_order: List[str]) -> List[Tuple[int, int]]:
    """Возвращает список координат кольца заданного радиуса вокруг центра."""
    if radius == 0:
        return [center]
    
    ring = []
    # Начинаем с движения строго в одном направлении на расстояние radius
    start_dir = DIRECTIONS[neighbor_order[0]]
    current = (center[0] + start_dir[0] * radius, center[1] + start_dir[1] * radius)
    
    # Чтобы обойти кольцо, используем стандартный обход:
    walk_directions = ['SE', 'S', 'SW', 'NW', 'N', 'NE']
    if neighbor_order[0] != 'N':
        idx = DEFAULT_NEIGHBOR_ORDER.index(neighbor_order[0])
        # Корректируем направления обхода в зависимости от начального смещения
        walk_directions = DEFAULT_NEIGHBOR_ORDER[(idx + 2) % 6:] + DEFAULT_NEIGHBOR_ORDER[:(idx + 2) % 6]
    
    for direction_name in walk_directions:
        move = DIRECTIONS[direction_name]
        for _ in range(radius):
            ring.append(current)
            current = hex_add(current, move)
    return ring


class HexPlacementEngine:
    def __init__(self, 
                 nodes_data: List[Dict[str, Any]], 
                 root_pos: Tuple[int, int] = (0, 0),
                 neighbor_order: List[str] = None,
                 strategy: str = "sectorization_with_quotas",
                 max_k: int = 3,
                 max_search_radius: int = 50,
                 max_rollbacks: int = 100,
                 max_bridges_per_phase: int = 5,
                 seed: int = 42):
        
        self.raw_nodes = nodes_data
        self.root_pos = root_pos
        self.neighbor_order = neighbor_order or DEFAULT_NEIGHBOR_ORDER
        self.strategy = strategy
        self.max_k = max_k
        self.max_search_radius = max_search_radius
        self.max_rollbacks = max_rollbacks
        self.max_bridges_per_phase = max_bridges_per_phase
        self.seed = seed
        
        # Настройка генератора случайных чисел для детерминизма
        random.seed(self.seed)
        
        # Состояние размещения
        self.grid: Dict[Tuple[int, int], str] = {}  # (q, r) -> node_id
        self.node_positions: Dict[str, Tuple[int, int]] = {}  # node_id -> (q, r)
        self.node_metadata: Dict[str, Dict[str, Any]] = {}  # node_id -> node_data
        
        # Логирование и транзакции
        self.logs: List[Dict[str, Any]] = []
        self.step_counter = 0
        self.rollback_counter = 0
        
        # Иерархия дерева
        self.tree: Dict[str, List[str]] = {}  # parent_id -> list of child_ids
        self.root_id: Optional[str] = None
        self.node_by_id: Dict[str, Dict[str, Any]] = {}
        
        # Сектора школ для стратегии sectorization_with_quotas
        self.school_sectors: Dict[str, float] = {}  # school_id -> угол центра сектора в радианах
        
        self._build_and_validate_tree()

    def _log_action(self, action: str, node_id: str, node_type: str, 
                    parent_id: Optional[str], position: Optional[Tuple[int, int]], 
                    phase_id: str, removed_steps: int = 0, reason: str = ""):
        self.step_counter += 1
        log_entry = {
            "step_id": self.step_counter,
            "action": action,
            "node_id": node_id,
            "node_type": node_type,
            "parent_id": parent_id,
            "position": position,
            "phase_id": phase_id,
            "removed_steps": removed_steps,
            "reason": reason
        }
        self.logs.append(log_entry)

    def _build_and_validate_tree(self):
        """Проверяет инварианты структуры данных и строит дерево."""
        for n in self.raw_nodes:
            nid = n['id']
            self.node_by_id[nid] = n
            self.node_metadata[nid] = n
            if n['parent_id'] is None:
                if self.root_id is not None:
                    raise ValueError("Ошибка инварианта: Найдено более одного root узла.")
                self.root_id = nid
            self.tree[nid] = []

        if self.root_id is None:
            raise ValueError("Ошибка инварианта: Root узел отсутствует.")

        # Заполнение связей
        for nid, n in self.node_by_id.items():
            pid = n['parent_id']
            if pid is not None:
                if pid not in self.node_by_id:
                    raise ValueError(f"Ошибка инварианта: parent_id '{pid}' для узла '{nid}' не существует.")
                self.tree[pid].append(nid)

        # Детекция циклов через DFS
        visited = set()
        path = set()

        def dfs(node):
            if node in path:
                raise ValueError(f"Ошибка инварианта: Обнаружен цикл в узле {node}")
            path.add(node)
            for child in self.tree.get(node, []):
                dfs(child)
            path.remove(node)
            visited.add(node)

        dfs(self.root_id)
        if len(visited) != len(self.node_by_id):
            raise ValueError("Ошибка инварианта: В структуре присутствуют изолированные циклы.")

    def _get_node_color(self, node_id: str) -> str:
        """Определяет цвет узла в соответствии с ТЗ."""
        meta = self.node_metadata.get(node_id)
        if not meta:
            return "neutral"  # Дефолт для мостов
        ntype = meta.get('type')
        desc = meta.get('description', '')
        
        if ntype == 'root':
            return 'neutral'
        elif ntype == 'school':
            return 'green'
        elif ntype == 'class':
            return 'muted orange'
        elif ntype == 'student':
            if '<g:m>' in desc:
                return 'blue'
            elif '<g:f>' in desc:
                return 'pink'
            return 'blue'
        elif ntype == 'bridge':
            return 'yellow'
        return 'neutral'

    def _calculate_sub_tree_sizes(self) -> Dict[str, int]:
        """Считает размеры поддеревьев для оценки площадей секторов."""
        sizes = {}
        def compute(nid):
            size = 1
            for child in self.tree.get(nid, []):
                size += compute(child)
            sizes[nid] = size
            return size
        compute(self.root_id)
        return sizes

    def _setup_sectors(self):
        """Разбивает гексагональное пространство вокруг корня на угловые сектора для школ."""
        schools = self.tree.get(self.root_id, [])
        if not schools:
            return
        
        sizes = self._calculate_sub_tree_sizes()
        total_size = sum(sizes[sch] for sch in schools)
        
        current_angle = 0.0
        for sch in schools:
            sch_size = sizes[sch]
            sector_width = (sch_size / total_size) * 2 * math.pi
            self.school_sectors[sch] = current_angle + sector_width / 2
            current_angle += sector_width

    def _get_node_sector_score(self, pos: Tuple[int, int], target_angle: float) -> float:
        """Считает штраф за отклонение позиции от целевого угла сектора школы."""
        if pos == self.root_pos:
            return 0.0
        x = 1.5 * pos[0]
        y = math.sqrt(3) * (pos[1] + pos[0] / 2.0)
        pos_angle = math.atan2(y, x)
        if pos_angle < 0:
            pos_angle += 2 * math.pi
            
        diff = abs(pos_angle - target_angle)
        if diff > math.pi:
            diff = 2 * math.pi - diff
        return diff

    def _find_free_tiles(self, parent_pos: Tuple[int, int], school_id: Optional[str] = None) -> List[Tuple[int, int]]:
        """Ищет доступные тайлы вокруг родителя/мостов по выбранной стратегии."""
        candidates = []
        
        if self.strategy == "strict_adjacent":
            for d in self.neighbor_order:
                move = DIRECTIONS[d]
                pos = hex_add(parent_pos, move)
                if pos not in self.grid:
                    candidates.append(pos)
            return candidates

        elif self.strategy == "k_nearest":
            for k in range(1, self.max_k + 1):
                ring = get_hex_ring(parent_pos, k, self.neighbor_order)
                for pos in ring:
                    if pos not in self.grid:
                        candidates.append(pos)
                if candidates:
                    return candidates
            return candidates

        elif self.strategy == "sectorization_with_quotas":
            for r in range(1, self.max_search_radius + 1):
                ring = get_hex_ring(parent_pos, r, self.neighbor_order)
                valid_in_ring = [pos for pos in ring if pos not in self.grid]
                
                if valid_in_ring:
                    if school_id and school_id in self.school_sectors:
                        target_angle = self.school_sectors[school_id]
                        valid_in_ring.sort(key=lambda p: (hex_dist(parent_pos, p), self._get_node_sector_score(p, target_angle)))
                    else:
                        valid_in_ring.sort(key=lambda p: hex_dist(parent_pos, p))
                    
                    candidates.extend(valid_in_ring)
                    return candidates
            return candidates

        return candidates

    def _get_associated_school(self, node_id: str) -> Optional[str]:
        """Определяет, к какой школе относится узел, поднимаясь вверх по дереву."""
        current = node_id
        while current:
            meta = self.node_metadata.get(current)
            if meta and meta.get('type') == 'school':
                return current
            if current not in self.node_by_id:
                 break
            current = self.node_by_id[current]['parent_id']
        return None

    def _place_node_actual(self, node_id: str, pos: Tuple[int, int], phase_id: str, node_type: str, parent_id: Optional[str]):
        """Физически занимает тайл на сетке и логирует шаг."""
        self.grid[pos] = node_id
        self.node_positions[node_id] = pos
        self._log_action("place", node_id, node_type, parent_id, pos, phase_id)

    def _rollback_phase_ui(self, snapshot: List[Tuple[int, Tuple[int, int], str]], phase_id: str, reason: str):
        """Откатывает изменения, сделанные в текущей фазе размещения."""
        self.rollback_counter += 1
        if self.rollback_counter > self.max_rollbacks:
            raise RuntimeError(f"Превышен лимит откатов (max_rollbacks={self.max_rollbacks}). Критическое завершение.")
        
        removed_steps = len(snapshot)
        for _, pos, node_id in reversed(snapshot):
            if pos in self.grid:
                del self.grid[pos]
            if node_id in self.node_positions:
                del self.node_positions[node_id]
        
        self._log_action(
            action="rollback_phase",
            node_id="",
            node_type="",
            parent_id=None,
            position=None,
            phase_id=phase_id,
            removed_steps=removed_steps,
            reason=reason
        )

    def run_placement(self) -> bool:
        """Запускает основной цикл размещения дерева по фазам."""
        if self.strategy == "sectorization_with_quotas":
            self._setup_sectors()

        # Размещение корня дерева
        self._place_node_actual(self.root_id, self.root_pos, phase_id=f"PHASE_{self.root_id}", node_type="root", parent_id=None)

        # Стек для обхода дерева в ширину
        queue = [(self.root_id, list(self.tree[self.root_id]))]

        while queue:
            parent_id, children_to_place = queue.pop(0)
            if not children_to_place:
                continue

            phase_id = f"PHASE_{parent_id}"
            school_id = self._get_associated_school(parent_id)
            
            placement_hubs = [self.node_positions[parent_id]]
            bridges_created_in_phase = 0
            phase_success = False
            
            while not phase_success:
                snapshot = []
                local_children = list(children_to_place)
                success_local = True
                
                for child_id in local_children:
                    child_meta = self.node_by_id[child_id]
                    
                    free_tiles = []
                    for hub_pos in placement_hubs:
                        free_tiles.extend(self._find_free_tiles(hub_pos, school_id))
                    
                    free_tiles = list(dict.fromkeys(free_tiles))
                    free_tiles = [p for p in free_tiles if p not in self.grid]
                    
                    if not free_tiles:
                        success_local = False
                        break
                    
                    target_pos = free_tiles[0]
                    orig_parent_pos = self.node_positions[parent_id]
                    if hex_dist(orig_parent_pos, target_pos) > self.max_search_radius:
                        success_local = False
                        break
                        
                    self._place_node_actual(child_id, target_pos, phase_id, child_meta['type'], parent_id)
                    snapshot.append((self.step_counter, target_pos, child_id))
                
                if success_local:
                    phase_success = True
                    for child_id in children_to_place:
                        if self.tree.get(child_id):
                            queue.append((child_id, list(self.tree[child_id])))
                else:
                    self._rollback_phase_ui(snapshot, phase_id, reason="No free tiles or max_radius exceeded")
                    
                    if bridges_created_in_phase >= self.max_bridges_per_phase:
                        raise RuntimeError(f"Превышен лимит мостов на фазу ({self.max_bridges_per_phase}) в {phase_id}.")
                    
                    bridges_created_in_phase += 1
                    bridge_id = f"BRIDGE_{parent_id}_{bridges_created_in_phase}"
                    
                    bridge_tiles = []
                    for hub_pos in placement_hubs:
                        bridge_tiles.extend(self._find_free_tiles(hub_pos, school_id))
                    bridge_tiles = list(dict.fromkeys(bridge_tiles))
                    bridge_tiles = [p for p in bridge_tiles if p not in self.grid]
                    
                    if not bridge_tiles:
                        raise RuntimeError(f"Невозможно разместить даже служебный мост в фазе {phase_id}.")
                        
                    bridge_pos = bridge_tiles[0]
                    self.node_metadata[bridge_id] = {"id": bridge_id, "type": "bridge", "description": "Служебный мост"}
                    self._place_node_actual(bridge_id, bridge_pos, phase_id, "bridge", parent_id)
                    placement_hubs.append(bridge_pos)

        self._validate_success_criteria()
        return True

    def _validate_success_criteria(self):
        """Проверка критериев успеха в соответствии с требованиями ТЗ."""
        for nid in self.node_by_id:
            if nid not in self.node_positions:
                raise ValueError(f"Критерий провален: Узел {nid} не был размещен.")
        
        pos_count = {}
        for nid, pos in self.node_positions.items():
            if pos in pos_count:
                raise ValueError(f"Критерий провален: Координату {pos} делят несколько узлов.")
            pos_count[pos] = nid
            
        print(">> Валидация инвариантов и критериев успеха пройдена успешно!")


def main():
    try:
        with open('ndf_3_schools_stem_v1_00.json', 'r', encoding='utf-8') as f:
            dataset = json.load(f)
    except FileNotFoundError:
        print("Файл датасета не найден. Используется мини-дамп для демонстрации.")
        dataset = {
            "nodes": [
                {"id": "ROOT", "parent_id": None, "type": "root", "description": "Корень"},
                {"id": "SCH_32", "parent_id": "ROOT", "type": "school", "description": "Школа №32"},
                {"id": "SCH_32_G5A", "parent_id": "SCH_32", "type": "class", "description": "5-А"},
                {"id": "SCH_32_G5A_STU01", "parent_id": "SCH_32_G5A", "type": "student", "description": "Олег <g:m>"},
                {"id": "SCH_32_G5A_STU02", "parent_id": "SCH_32_G5A", "type": "student", "description": "Анна <g:f>"}
            ]
        }

    engine = HexPlacementEngine(
        nodes_data=dataset['nodes'],
        strategy="sectorization_with_quotas",
        max_search_radius=30,
        max_rollbacks=200,
        max_bridges_per_phase=5,
        seed=1337
    )
    
    try:
        engine.run_placement()
        
        print(f"Размещение завершено. Всего шагов лога: {len(engine.logs)}")
        print(f"Использовано тайлов на сетке: {len(engine.grid)}")
        
        # Сохраняем финальные позиции узлов с их цветами для рендеринга на фронтенде
        output_data = []
        for nid, pos in engine.node_positions.items():
            output_data.append({
                "id": nid,
                "q": pos[0],
                "r": pos[1],
                "color": engine._get_node_color(nid),
                "meta": engine.node_metadata[nid]
            })
            
        with open('hex_placement_output.json', 'w', encoding='utf-8') as out_f:
            json.dump(output_data, out_f, ensure_ascii=False, indent=2)
            print("Результат координат сохранен в 'hex_placement_output.json'")

        with open('placement_execution.log', 'w', encoding='utf-8') as log_f:
            json.dump(engine.logs, log_f, ensure_ascii=False, indent=2)
            print("Полный лог выполнения сохранен в 'placement_execution.log'")
            
    except Exception as e:
        print(f"Ошибка выполнения алгоритма: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()